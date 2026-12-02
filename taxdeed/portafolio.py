"""Portafolios de inversion armados con las subastas de la base.

Cada portafolio sale en dos PDF:
  - cliente: fotos y tres cifras redondeadas por propiedad (puja inicial, assessed
    value y valor comercial). Nada que permita ubicar la subasta.
  - interno: todo lo demas: donde es, cuando se remata, cuanto se espera pagar de
    verdad, cuanto cuesta cerrar, cuanto se puede ganar y que riesgos tiene.

Lo central del analisis interno: la puja inicial NO es el precio. En las subastas
ya cerradas que tenemos en la base, las casas se vendieron entre 5 y 13 veces la
puja inicial y los lotes chicos entre 1.6 y 4.4 veces. Por eso cada propiedad se
evalua con tres escenarios de precio final y una puja maxima recomendada.
"""
import base64
import html
import json
import math
import os
import re
import statistics as st
import subprocess
import tempfile
from datetime import date

import requests

from . import fema, fotos

# ---------------------------------------------------------------- supuestos
# precio final / valor de mercado, medido en las subastas ya cerradas de la base
# (8 casas y lotes con valor de mercado del catastro: mediana 0.67, rango 0.23-0.82;
# las que estaban en buen estado se fueron cerca de 0.80). Los compradores pujan
# contra el valor de mercado, no contra el assessed value, que puede tener tope.
FINAL_CASA = {"optimista": 0.55, "base": 0.70, "conservador": 0.82}
# precio final / puja inicial, observado en lotes chicos ya cerrados (1.6x a 4.4x)
FINAL_LOTE_CHICO = {"optimista": 1.6, "base": 2.5, "conservador": 4.4}
# lotes en buenos barrios: mismo criterio contra el valor de mercado, sin bajar de
# varias veces la puja inicial (los lotes baratos siempre suben)
FINAL_LOTE = {"optimista": (2.0, 0.45), "base": (3.0, 0.65), "conservador": (4.0, 0.81)}

DOC_STAMPS = 0.0070          # impuesto de documentos de Florida sobre el precio del deed
REGISTRO = 150               # registro del deed
QUIET_TITLE = 2_500          # juicio para dejar el titulo limpio (rango usual 1,500-3,500)
QUIET_TITLE_CHICO = 1_800
REPARACION = 0.10            # reserva de reparaciones en casas que no se pueden ver por dentro
TENENCIA = 0.01              # 6 meses de seguro, impuestos y servicios, sobre el valor
# por estado: impuesto sobre el precio y registro del deed. Texas no tiene impuesto
# de transferencia; Florida cobra doc stamps
COSTOS = {"FL": {"impuesto": DOC_STAMPS, "registro": REGISTRO},
          "TX": {"impuesto": 0.0, "registro": 100}}
# Texas (Tax Code 34.21): el dueno anterior puede recuperar la propiedad pagando lo
# que pago el comprador mas una prima. Mientras corre el plazo no conviene reparar
# ni revender: el dinero queda inmovilizado (si redimen, se cobra la prima)
REDENCION_TX = {"plazo": "180 dias (2 anios si era vivienda principal o tierra agricola)",
                "prima": "25% el primer anio, 50% el segundo"}
REGLA_70 = 0.70              # puja maxima de casa: 70% del valor comercial menos costos
REGLA_LOTE = 0.60            # puja maxima de lote: 60% del valor comercial menos costos

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]
LOGO = os.environ.get("TAXDEED_LOGO", os.path.join("imagenes", "logo.png"))
FOTOS_DIR = os.path.join("fichas", "fotos")


# ---------------------------------------------------------------- numeros
def dinero(n):
    if n is None:
        return "-"
    return f"-${-n:,.0f}" if n < 0 else f"${n:,.0f}"


def _paso(n):
    if n < 10_000:
        return 500
    if n < 100_000:
        return 1_000
    if n < 1_000_000:
        return 5_000
    return 100_000


def menos_de(n):
    """Cota superior redonda y verdadera: 1,716 -> 'Menos de $2,000'."""
    p = _paso(n)
    tope = math.floor(n / p) * p + p
    return f"Menos de ${tope:,.0f}"


def mas_de(n):
    """Cota inferior redonda y verdadera: 385,000 -> 'Mas de $380,000'."""
    p = _paso(n)
    piso = math.floor((n - 1) / p) * p
    return f"Más de ${piso:,.0f}"


# ---------------------------------------------------------------- economia
def _extra(estado):
    return {"redencion": REDENCION_TX} if estado == "TX" else {}


def economia_casa(bid, mercado, estado="FL"):
    c = COSTOS.get(estado, COSTOS["FL"])
    fijos = c["registro"] + QUIET_TITLE
    reparacion = REPARACION * mercado
    tenencia = TENENCIA * mercado
    esc = {}
    for nombre, k in FINAL_CASA.items():
        final = max(bid, k * mercado)
        costo = final * (1 + c["impuesto"]) + fijos + reparacion + tenencia
        esc[nombre] = {"final": final, "costo": costo, "ganancia": mercado - costo,
                       "retorno": (mercado - costo) / costo}
    maxima = REGLA_70 * mercado - reparacion - tenencia - fijos
    return {"escenarios": esc, "puja_maxima": maxima, "reparacion": reparacion,
            "tenencia": tenencia, "fijos": fijos, **_extra(estado)}


def economia_lote(bid, mercado, estado="FL"):
    c = COSTOS.get(estado, COSTOS["FL"])
    fijos = c["registro"] + QUIET_TITLE
    esc = {}
    for nombre, (veces, frac) in FINAL_LOTE.items():
        final = max(bid * veces, frac * mercado, bid)
        costo = final * (1 + c["impuesto"]) + fijos
        esc[nombre] = {"final": final, "costo": costo, "ganancia": mercado - costo,
                       "retorno": (mercado - costo) / costo if costo else 0}
    maxima = REGLA_LOTE * mercado - fijos
    return {"escenarios": esc, "puja_maxima": maxima, "fijos": fijos, **_extra(estado)}


def economia_lote_chico(bid, estado="FL"):
    c = COSTOS.get(estado, COSTOS["FL"])
    fijos = 100 + QUIET_TITLE_CHICO
    esc = {}
    for nombre, veces in FINAL_LOTE_CHICO.items():
        final = bid * veces
        esc[nombre] = {"final": final, "costo": final * (1 + c["impuesto"]) + fijos}
    return {"escenarios": esc, "fijos": fijos, **_extra(estado)}


# ---------------------------------------------------------------- fotos
def foto_aerea(lon, lat, nombre, zoom, ancho=900, alto=560):
    """Imagen satelital de Esri centrada en la parcela (se guarda una sola vez)."""
    os.makedirs(FOTOS_DIR, exist_ok=True)
    ruta = os.path.join(FOTOS_DIR, f"{nombre}.jpg")
    if os.path.exists(ruta) and os.path.getsize(ruta) > 5_000:
        return ruta
    for z in (zoom, zoom * 1.4, zoom * 2):         # muy cerca a veces devuelve error
        r = requests.get(fotos.url_aerea(lon, lat, ancho, alto, z), timeout=90)
        if r.status_code == 200 and len(r.content) > 5_000:
            with open(ruta, "wb") as f:
                f.write(r.content)
            return ruta
    return None


def _uri(ruta):
    if not ruta or not os.path.exists(ruta):
        return ""
    tipo = "image/png" if ruta.lower().endswith(".png") else "image/jpeg"
    with open(ruta, "rb") as f:
        return f"data:{tipo};base64," + base64.b64encode(f.read()).decode()


def _fecha_txt(d=None):
    d = d or date.today()
    return f"{d.day} {MESES[d.month - 1]} {d.year}"


# ---------------------------------------------------------------- PDF
CSS = """
@page { size: __PAGINA__; margin: 0; }
* { box-sizing: border-box; }
body { margin: 0; font-family: "Segoe UI", Helvetica, Arial, sans-serif; color: #12243A;
       -webkit-print-color-adjust: exact; print-color-adjust: exact; }
.pag { width: __ANCHO__; height: __ALTO__; position: relative; overflow: hidden;
       page-break-after: always; background: #fff; }
.cab { background: #111; height: 22mm; display: flex; align-items: center;
       justify-content: space-between; padding: 0 9mm; }
.cab img { height: 16mm; }
.marca { color: #E8B94A; font-size: 10.5pt; letter-spacing: .2em; font-weight: 700;
         text-align: right; }
.sub { color: #9AA3AD; font-size: 8.5pt; margin-top: 1mm; letter-spacing: 0;
       font-weight: 400; }
.oro { height: 1.2mm; background: #D4A42C; }
.et { position: absolute; left: 0; bottom: 0; background: rgba(17,17,17,.82); color: #E8B94A;
      font-size: 8pt; letter-spacing: .14em; font-weight: 700; padding: 1.2mm 3mm; }
.anillo { position: absolute; left: 50%; top: 50%; width: 15%; aspect-ratio: 1;
          transform: translate(-50%,-50%); border: .9mm solid #E8B94A; border-radius: 50%;
          box-shadow: 0 0 0 .5mm rgba(0,0,0,.35); }
.cifra { border: 1px solid #E2E6EC; border-radius: 1.2mm; padding: 5mm 6mm; margin-bottom: 4mm;
         background: #FCFCFD; }
.cifra.uno { border-top: .9mm solid #D4A42C; }
.cifra .l { color: #8A94A2; font-size: 8pt; letter-spacing: .16em; font-weight: 700;
            text-transform: uppercase; }
.cifra .v { font-size: 22pt; font-weight: 700; letter-spacing: -.4pt; margin-top: 1mm; }
h1 { font-size: 26pt; margin: 0; letter-spacing: -.5pt; }
h2 { color: #B8860B; font-size: 9pt; letter-spacing: .16em; text-transform: uppercase;
     margin: 6mm 0 2.5mm; padding-bottom: 1.5mm; border-bottom: 1px solid #E2E6EC; }
table { border-collapse: collapse; width: 100%; }
td, th { font-size: 8.6pt; padding: 1.3mm 2mm 1.3mm 0; text-align: left; vertical-align: top; }
th { color: #8A94A2; font-size: 7pt; letter-spacing: .08em; text-transform: uppercase;
     border-bottom: 1px solid #E2E6EC; }
tr.f td { border-bottom: 1px solid #F0F3F7; }
.n { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.nota { background: #FFFBF0; border: 1px solid #EFE0B8; border-radius: 1.2mm;
        padding: 3mm 4mm; font-size: 8.4pt; line-height: 1.5; }
.pie { position: absolute; left: 9mm; right: 9mm; bottom: 5mm; color: #8A94A2;
       font-size: 7pt; border-top: 1px solid #E2E6EC; padding-top: 1.5mm; }
.chip { display: inline-block; padding: .6mm 2.4mm; border-radius: 3mm; font-size: 7.5pt;
        font-weight: 700; color: #fff; }
"""


def cabecera(fecha_txt):
    return (f'<div class="cab"><img src="{_uri(LOGO)}"><div class="marca">NORA FERNÁNDEZ '
            f'INVESTMENT<div class="sub">norafernandezinvestment.com &nbsp;·&nbsp; {fecha_txt} '
            f'&nbsp;·&nbsp; USD</div></div></div><div class="oro"></div>')


def foto_html(ruta, alto, etiqueta, marcar=False):
    src = _uri(ruta)
    if not src:
        return (f'<div style="height:{alto};background:#E9EDF2;display:flex;align-items:center;'
                f'justify-content:center;color:#8A94A2;font-size:9pt;border-radius:1mm">'
                f'sin imagen</div>')
    return (f'<div style="position:relative;height:{alto};border-radius:1mm;overflow:hidden">'
            f'<img src="{src}" style="width:100%;height:100%;object-fit:cover;display:block">'
            f'{"<div class=anillo></div>" if marcar else ""}'
            f'<div class="et">{html.escape(etiqueta)}</div></div>')


def a_pdf(paginas, salida, horizontal=True):
    ancho, alto = ("297mm", "210mm") if horizontal else ("210mm", "297mm")
    css = (CSS.replace("__PAGINA__", "A4 landscape" if horizontal else "A4")
              .replace("__ANCHO__", ancho).replace("__ALTO__", alto))
    doc = (f'<!doctype html><html lang="es"><head><meta charset="utf-8"><style>{css}</style>'
           f'</head><body>{"".join(paginas)}</body></html>')
    tmp = os.path.join(tempfile.gettempdir(), os.path.basename(salida) + ".html")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(doc)
    salida = os.path.abspath(salida)
    os.makedirs(os.path.dirname(salida), exist_ok=True)
    chrome = None
    for base in (os.environ.get("PROGRAMFILES", ""), os.environ.get("PROGRAMFILES(X86)", ""),
                 os.environ.get("LOCALAPPDATA", "")):
        c = os.path.join(base, r"Google\Chrome\Application\chrome.exe") if base else ""
        if c and os.path.exists(c):
            chrome = c
            break
    subprocess.run([chrome, "--headless", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={salida}", "file:///" + tmp.replace("\\", "/")],
                   check=True, capture_output=True, timeout=300)
    return salida
