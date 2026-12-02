"""Dos tarjetas en PNG de una propiedad: una para el cliente y otra para nosotros.

- cliente(): solo la foto y tres numeros (puja inicial, assessed value y valor
  comercial estimado). Nada que identifique la propiedad: sin direccion, sin
  numero de parcela, sin condado y sin estado.
- interno(): la misma propiedad con todo: direccion, identificadores, datos del
  inmueble segun el condado, las ventas comparables y de donde sale cada cifra.

Las imagenes se arman como HTML y las fotografia el Chrome que ya esta instalado.
"""
import base64
import html
import os
import subprocess
import tempfile

ESCALA = 2                      # 2 = PNG al doble de resolucion (se ve nitido)


def chrome():
    for base in (os.environ.get("PROGRAMFILES", ""), os.environ.get("PROGRAMFILES(X86)", ""),
                 os.environ.get("LOCALAPPDATA", "")):
        if not base:
            continue
        ruta = os.path.join(base, r"Google\Chrome\Application\chrome.exe")
        if os.path.exists(ruta):
            return ruta
    raise SystemExit("no se encontro chrome.exe")


def _uri(ruta):
    """La imagen incrustada en el HTML, para que la foto este cuando se dispare."""
    if not ruta or not os.path.exists(ruta):
        return ""
    tipo = "image/png" if ruta.lower().endswith(".png") else "image/jpeg"
    with open(ruta, "rb") as f:
        return f"data:{tipo};base64," + base64.b64encode(f.read()).decode()


def png(cuerpo, salida, ancho, alto, fondo="#ffffff"):
    """Dibuja el HTML y guarda la captura."""
    pagina = (f'<!doctype html><html><head><meta charset="utf-8"><style>'
              f'*{{box-sizing:border-box}}html,body{{margin:0;padding:0;background:{fondo};'
              f'width:{ancho}px;height:{alto}px;overflow:hidden;'
              f'font-family:"Segoe UI",Helvetica,Arial,sans-serif;'
              f'-webkit-font-smoothing:antialiased}}</style></head><body>{cuerpo}</body></html>')
    tmp = os.path.join(tempfile.gettempdir(), "tarjeta_taxdeed.html")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(pagina)
    salida = os.path.abspath(salida)
    os.makedirs(os.path.dirname(salida) or ".", exist_ok=True)
    subprocess.run([chrome(), "--headless", "--disable-gpu", "--hide-scrollbars",
                    f"--force-device-scale-factor={ESCALA}",
                    f"--window-size={ancho},{alto}", f"--screenshot={salida}",
                    "file:///" + tmp.replace("\\", "/")],
                   check=True, capture_output=True, timeout=180)
    return salida


def dinero(n):
    """Numero -> '$1,716'. Si ya viene texto (p.ej. 'Menos de $56,000'), se deja igual."""
    if isinstance(n, str):
        return n
    return f"${n:,.0f}" if n not in (None, "") else "-"


# ----------------------------------------------------------------- cliente
CLIENTE = """
<div style="width:1100px;height:1170px;padding:46px 48px;background:#0E1D2B;color:#fff">
  <div style="border-radius:16px;overflow:hidden;height:620px;background:#1B2A3A">
    __FOTO__
  </div>
  <div style="margin-top:40px">__BLOQUES__</div>
  __PIE__
</div>
"""
BLOQUE_CLIENTE = """
  <div style="background:#15293B;border:1px solid #27405A;border-radius:14px;
              padding:26px 30px;margin-bottom:20px;display:flex;align-items:center;
              justify-content:space-between">
    <div style="color:#8FA6BC;font-size:17px;letter-spacing:.18em;text-transform:uppercase;
                font-weight:600">__L__</div>
    <div style="font-size:__T__px;font-weight:700;color:__C__;letter-spacing:-1px">__V__</div>
  </div>
"""


def cliente(foto, puja, assessed, comercial, salida="fichas/cliente.png", nota=""):
    """Tarjeta para mostrarle al cliente: foto y tres numeros, nada mas."""
    img = _uri(foto)
    bloques = ""
    for etiqueta, valor, color, tam in (
            ("Puja inicial", dinero(puja), "#5BD98A", 62),
            ("Assessed value", dinero(assessed), "#FFFFFF", 50),
            ("Valor comercial", dinero(comercial), "#E8B94A", 50)):
        bloques += (BLOQUE_CLIENTE.replace("__L__", etiqueta).replace("__V__", valor)
                    .replace("__C__", color).replace("__T__", str(tam)))
    cuerpo = (CLIENTE
              .replace("__FOTO__", f'<img src="{img}" style="width:100%;height:100%;'
                                   f'object-fit:cover">' if img else "")
              .replace("__BLOQUES__", bloques)
              .replace("__PIE__", f'<div style="color:#8FA6BC;font-size:14px;margin-top:6px">'
                                  f'{html.escape(nota)}</div>' if nota else ""))
    return png(cuerpo, salida, 1100, 1170, "#0E1D2B")


# ----------------------------------------------------------------- interno
INTERNO = """
<div style="width:1240px;height:__ALTO__px;padding:34px 38px;background:#fff;color:#12243A">
  <div style="border-bottom:3px solid #B8860B;padding-bottom:13px;margin-bottom:20px">
    <div style="color:#B8860B;font-size:12px;letter-spacing:.2em;font-weight:700">
      __ETIQUETA__</div>
    <div style="font-size:30px;font-weight:700;margin-top:3px">__TITULO__</div>
    <div style="color:#6B7A8D;font-size:15px">__SUBTITULO__</div>
  </div>
  <div style="display:flex;gap:22px">
    <div style="width:470px">
      __FOTOS__
      <div style="margin-top:14px;background:#F3F9F4;border:1px solid #BBD9C2;border-radius:11px;
                  padding:15px 18px">
        <div style="color:#5B7B63;font-size:11px;letter-spacing:.1em;font-weight:700">
          VALOR COMERCIAL ESTIMADO</div>
        <div style="font-size:35px;font-weight:700;color:#1B6E33;letter-spacing:-.8px">__COM__</div>
        <div style="color:#5B7B63;font-size:12.5px;margin-top:4px">__COM_NOTA__</div>
      </div>
    </div>
    <div style="flex:1">__COLUMNAS__</div>
  </div>
  __COMPS__
  <div style="margin-top:16px;color:#6B7A8D;font-size:11.5px;border-top:1px solid #DFE5EC;
              padding-top:9px">__PIE__</div>
</div>
"""


def _tabla(titulo, filas):
    f = "".join(
        f'<tr><td style="color:#6B7A8D;padding:4px 12px 4px 0;white-space:nowrap;'
        f'font-size:12.5px">{html.escape(str(k))}</td>'
        f'<td style="padding:4px 0;font-size:13.5px;font-weight:600">{v}</td></tr>'
        for k, v in filas)
    return (f'<div style="color:#B8860B;font-size:11px;letter-spacing:.14em;font-weight:700;'
            f'margin:0 0 6px">{titulo}</div>'
            f'<table style="width:100%;border-collapse:collapse;margin-bottom:16px">{f}</table>')


def interno(fotos_, titulo, subtitulo, secciones, comercial, comercial_nota, comps=None,
            etiqueta="FICHA INTERNA", pie="", salida="fichas/interno.png", alto=1580):
    imgs = "".join(f'<img src="{_uri(r)}" style="width:100%;height:{h}px;object-fit:cover;'
                   f'border-radius:11px;margin-bottom:12px;border:1px solid #DFE5EC">'
                   for r, h in fotos_ if _uri(r))
    columnas = "".join(_tabla(t, f) for t, f in secciones)
    bloque_comps = ""
    if comps:
        filas = "".join(
            f'<tr><td style="padding:4px 10px 4px 0;font-size:12.5px">{html.escape(c[0])}</td>'
            f'<td style="padding:4px 10px 4px 0;font-size:12.5px;text-align:right">{c[1]}</td>'
            f'<td style="padding:4px 10px 4px 0;font-size:12.5px;text-align:right">{c[2]}</td>'
            f'<td style="padding:4px 10px 4px 0;font-size:12.5px;text-align:right">{c[3]}</td>'
            f'<td style="padding:4px 0;font-size:12.5px;text-align:right">{c[4]}</td></tr>'
            for c in comps)
        bloque_comps = (
            '<div style="margin-top:14px">'
            '<div style="color:#B8860B;font-size:11px;letter-spacing:.14em;font-weight:700;'
            'margin-bottom:6px">VENTAS COMPARABLES EN LA MISMA ZONA (2025-2026)</div>'
            '<table style="width:100%;border-collapse:collapse">'
            '<tr style="color:#6B7A8D;font-size:10.5px;letter-spacing:.07em">'
            '<th style="text-align:left;padding-bottom:4px">DIRECCION</th>'
            '<th style="text-align:right;padding-bottom:4px">PRECIO</th>'
            '<th style="text-align:right;padding-bottom:4px">SUPERFICIE</th>'
            '<th style="text-align:right;padding-bottom:4px">$/PIE2</th>'
            '<th style="text-align:right;padding-bottom:4px">ANO</th></tr>'
            f'{filas}</table></div>')
    cuerpo = (INTERNO.replace("__ALTO__", str(alto)).replace("__ETIQUETA__", etiqueta)
              .replace("__TITULO__", html.escape(titulo))
              .replace("__SUBTITULO__", html.escape(subtitulo))
              .replace("__FOTOS__", imgs).replace("__COLUMNAS__", columnas)
              .replace("__COM__", dinero(comercial))
              .replace("__COM_NOTA__", html.escape(comercial_nota))
              .replace("__COMPS__", bloque_comps).replace("__PIE__", html.escape(pie)))
    return png(cuerpo, salida, 1240, alto)


# ------------------------------------------------- tarjeta de marca (cliente)
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]
LOGO = os.environ.get("TAXDEED_LOGO", os.path.join("imagenes", "logo.png"))


def _foto(ruta, alto, texto):
    src = _uri(ruta)
    if not src:
        return ""
    return (f'<div style="position:relative;flex:1;border-radius:3px;overflow:hidden;'
            f'background:#E9EDF2">'
            f'<img src="{src}" style="width:100%;height:{alto}px;object-fit:cover;display:block">'
            f'<div style="position:absolute;left:0;bottom:0;background:rgba(17,17,17,.82);'
            f'color:#E8B94A;font-size:12px;letter-spacing:.14em;font-weight:700;'
            f'padding:5px 11px">{html.escape(texto)}</div></div>')


def _cifra(etiqueta, valor, color, primero=False):
    borde = "3px solid #D4A42C" if primero else "1px solid #E2E6EC"
    return (f'<div style="border:1px solid #E2E6EC;border-top:{borde};border-radius:4px;'
            f'padding:22px 24px;margin-bottom:16px;background:#FCFCFD">'
            f'<div style="color:#8A94A2;font-size:12px;letter-spacing:.16em;font-weight:700;'
            f'text-transform:uppercase">{html.escape(etiqueta)}</div>'
            f'<div style="font-size:44px;font-weight:700;color:{color};letter-spacing:-1.2px;'
            f'margin-top:4px">{html.escape(valor)}</div></div>')


def cliente_marca(fotos, puja, assessed, comercial, salida="fichas/cliente_tarjeta.png",
                  fecha=None, logo=LOGO):
    """Tarjeta con la plantilla de la marca: fotos a la izquierda y las tres cifras
    a la derecha. Nada que identifique la propiedad.

    fotos: [(ruta, etiqueta), ...] la primera es la grande, hasta tres chicas.
    """
    from datetime import date
    hoy = fecha or date.today()
    texto_fecha = f"{hoy.day} {MESES[hoy.month - 1]} {hoy.year}"
    grande = _foto(fotos[0][0], 352, fotos[0][1]) if fotos else ""
    chicas = "".join(_foto(r, 180, t) for r, t in fotos[1:4])
    cuerpo = f"""
<div style="width:1400px;height:702px;background:#fff">
  <div style="background:#111;height:92px;display:flex;align-items:center;
              justify-content:space-between;padding:0 30px">
    <img src="{_uri(logo)}" style="height:66px">
    <div style="text-align:right">
      <div style="color:#E8B94A;font-size:15px;letter-spacing:.2em;font-weight:700">
        NORA FERNÁNDEZ INVESTMENT</div>
      <div style="color:#9AA3AD;font-size:12px;margin-top:3px">
        norafernandezinvestment.com &nbsp;·&nbsp; {texto_fecha} &nbsp;·&nbsp; USD</div>
    </div>
  </div>
  <div style="height:4px;background:#D4A42C"></div>
  <div style="display:flex;gap:22px;padding:24px 30px">
    <div style="width:830px">
      {grande}
      <div style="display:flex;gap:14px;margin-top:14px">{chicas}</div>
    </div>
    <div style="flex:1;display:flex;flex-direction:column;justify-content:center">
      {_cifra("Opening bid", dinero(puja), "#1B6E33", True)}
      {_cifra("Assessed value", dinero(assessed), "#12243A")}
      {_cifra("Valor comercial", dinero(comercial), "#B8860B")}
    </div>
  </div>
</div>"""
    return png(cuerpo, salida, 1400, 702)
