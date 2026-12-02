"""Busqueda de terrenos para construir, con criterio de realtor.

La pregunta que responde: de todo lo que hay en subasta, en que lotes tiene
sentido construir una casa de X dolares, con casas buenas alrededor.

Como lo decide:

1. El barrio. Se cruza el codigo postal de la propiedad con el valor tipico de
   una casa en ese codigo postal (dato publico de Zillow, un archivo por estado
   que se baja una vez y queda en datos/zhvi_fl.csv). Regla de realtor: no se
   construye una casa de 800 mil donde lo normal son 300 mil, porque no se
   recupera; y tampoco interesa un barrio muy por encima del presupuesto.
2. Que sea un lote y no un apartamento. Se descartan condominios y townhouses
   por la descripcion legal y la direccion (no se puede construir una casa ahi).
3. Que este vacio. Sin el catastro no hay un dato directo, asi que se usan las
   senales que si se tienen: direccion sin numero o "NOT ASSIGNED" (el condado
   no le asigna direccion a un lote baldio) y valor fiscal muy por debajo del
   valor de las casas del barrio (solo tierra).
4. El precio. La oferta de salida no deberia pasar del ~25% del valor de la casa
   que se piensa construir: por encima de eso el negocio se come el margen.
5. El riesgo de inundacion de FEMA, cuando esta analizado.

Lo que NO reemplaza: mirar la foto aerea y confirmar la parcela exacta en el
condado. El promedio del codigo postal miente (un mismo codigo postal tiene la
playa y el corredor industrial).

    python -m taxdeed.terrenos                 # casas de 500 a 800 mil
    python -m taxdeed.terrenos 300000 500000
    python -m taxdeed.terrenos --abrir         # ademas arma el listado y lo abre
"""
import csv
import html
import os
import re
import sys
import webbrowser
from datetime import date
from urllib.parse import quote_plus

from . import analisis as A, config, db, fema, fotos

ZHVI_FL = os.path.join("datos", "zhvi_fl.csv")
ZHVI_TX = os.path.join("datos", "zhvi_tx.csv")      # bajar_zhvi("TX", ZHVI_TX)
ZHVI_URL = ("https://files.zillowstatic.com/research/public_csvs/zhvi/"
            "Zip_zhvi_uc_sfr_tier_0.33_0.67_sm_sa_month.csv")
# condominios y townhouses: no sirven para construir una casa
NO_LOTE = re.compile(r"\bCOND\b|\bCONDO\b|CONDOMINIUM|\bUNIT\b|\bAPT\b|\bBLDG\b|TIMESHARE|"
                     r"\bWEEK\b|\bPAR \d|VILLAGE COND")


def bajar_zhvi(estado="FL", ruta=ZHVI_FL):
    """Baja el valor tipico de vivienda por codigo postal (Zillow, publico) y
    guarda solo las filas del estado. Son ~120 MB de descarga, una sola vez."""
    import io

    import requests

    r = requests.get(ZHVI_URL, timeout=600)
    r.raise_for_status()
    f = csv.reader(io.StringIO(r.content.decode("utf-8", "ignore")))
    cab = next(f)
    i_zip, i_st = cab.index("RegionName"), cab.index("State")
    i_city, i_cty = cab.index("City"), cab.index("CountyName")
    ult, hace12 = len(cab) - 1, len(cab) - 13
    os.makedirs(os.path.dirname(ruta) or ".", exist_ok=True)
    n = 0
    with open(ruta, "w", newline="", encoding="utf-8") as sal:
        w = csv.writer(sal)
        w.writerow(["zip", "ciudad", "condado", "valor", "valor_hace_12m", "fecha"])
        for fila in f:
            if fila[i_st] != estado or not fila[ult]:
                continue
            w.writerow([fila[i_zip], fila[i_city], fila[i_cty], round(float(fila[ult])),
                        round(float(fila[hace12])) if fila[hace12] else "", cab[ult]])
            n += 1
    return n


def valores_por_zip(rutas=(ZHVI_FL, ZHVI_TX)):
    """Florida y Texas juntos: los codigos postales no se repiten entre estados."""
    if not os.path.exists(rutas[0]):
        raise SystemExit(f"falta {rutas[0]}: corre primero taxdeed.terrenos.bajar_zhvi()")
    out = {}
    for ruta in rutas:
        if os.path.exists(ruta):
            out.update({r["zip"]: r for r in csv.DictReader(open(ruta, encoding="utf-8"))})
    return out


def codigo_postal(direccion):
    m = re.search(r"\b(\d{5})(?:-\d{4})?\s*$", (direccion or "").strip())
    return m.group(1) if m else None


def buscar(objetivo_min=500_000, objetivo_max=800_000, filas=None, solo_activas=True):
    """Terrenos donde tiene sentido construir una casa de ese precio.

    Devuelve las filas ordenadas por que tan buena es la senal de lote baldio y
    por el valor del barrio, cada una con:
      _zv       valor tipico de una casa en ese codigo postal
      _pista    por que parece un lote vacio
      _tope     cuanto deberia costar el lote como maximo (25% del objetivo)
    """
    zhvi = valores_por_zip()
    filas = db.cargar() if filas is None else filas
    # el barrio tiene que aguantar la casa que se quiere construir, sin pasarse:
    # al menos el 90% del objetivo bajo, y no mas del 150% del objetivo alto
    piso, techo = objetivo_min * 0.9, objetivo_max * 1.5
    tope_lote = objetivo_max * 0.25
    out = []
    for r in filas:
        A.enriquecer(r)
        if solo_activas and r.get("_estatus") not in (None, "", db.ACTIVA):
            continue
        z = zhvi.get(codigo_postal(r.get("Property Address")) or "")
        if not z:
            continue
        v = int(z["valor"])
        if not (piso <= v <= techo):
            continue
        if r["_bid"] and r["_bid"] > tope_lote:
            continue
        legal = (r.get("Legal Description") or "").upper()
        direccion = (r.get("Property Address") or "").upper()
        if NO_LOTE.search(legal) or NO_LOTE.search(direccion):
            continue
        ass = r["_assessed"]
        sin_direccion = ("UNASSIGNED" in direccion or "NOT ASSIGNED" in direccion
                         or not re.match(r"^\d", direccion))
        if sin_direccion:
            pista, fuerza = "sin direccion asignada (tipico de lote baldio)", 3
        elif ass and ass < 60_000:
            pista, fuerza = "valor fiscal muy bajo (parece solo tierra)", 3
        elif ass and ass < 0.35 * v:
            pista, fuerza = "valor fiscal muy por debajo del barrio", 2
        elif not ass:
            pista, fuerza = "el condado no publica valor fiscal", 1
        else:
            continue
        r.update(_zv=v, _zciudad=z["ciudad"], _zcondado=z["condado"],
                 _cp=codigo_postal(r.get("Property Address")), _pista=pista,
                 _fuerza=fuerza, _tope=tope_lote)
        out.append(r)
    fema.usar_cache(out)
    out.sort(key=lambda r: (-r["_fuerza"], -r["_zv"]))
    return out


def imprimir(filas, limite=30):
    print(f'{"barrio":>9}  {"oferta":>9}  {"fiscal":>9}  {"FEMA":<9}  ciudad / direccion')
    for r in filas[:limite]:
        riesgo = (r.get("_fema") or {}).get("riesgo", "sin analizar")
        print(f'{r["_zv"]:>9,}  {A.fmt_dinero(r["_bid"]):>9}  '
              f'{A.fmt_dinero(r["_assessed"]) or "s/d":>9}  {riesgo[:9]:<9}  '
              f'{r["_zciudad"][:14]:<14} {(r.get("Property Address") or "")[:42]}')
    print(f"\n{len(filas)} terrenos candidatos. Antes de ofertar: confirmar en el condado que "
          f"la parcela esta vacia,\nsu tamano, el uso permitido y los servicios; y mirar la "
          f"foto aerea (el promedio del codigo postal\nmezcla la playa con el corredor "
          f"industrial).")


COLOR = {"Alto": "#C62828", "Imposible construir": "#6A1B9A", "Moderado": "#EF6C00",
         "Bajo": "#2E7D32"}
PAGINA = """<!doctype html>
<html lang="es"><head><meta charset="utf-8"><title>Terrenos para construir</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
 :root{--tinta:#12243A;--suave:#6B7A8D;--linea:#DCE3EC;--azul:#0D47A1;--fondo:#F4F6F9}
 *{box-sizing:border-box}
 body{margin:0;background:var(--fondo);color:var(--tinta);font:15px "Segoe UI",Arial,sans-serif}
 .hoja{max-width:1180px;margin:0 auto;padding:22px 18px 60px}
 h1{font-size:25px;margin:0 0 4px}
 .sub{color:var(--suave);margin-bottom:18px}
 .aviso{background:#FFF8E1;border:1px solid #F0DFA8;border-radius:9px;padding:11px 14px;
        margin-bottom:20px;font-size:13.5px;line-height:1.55}
 .grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(330px,1fr));gap:16px}
 .t{background:#fff;border:1px solid var(--linea);border-radius:11px;overflow:hidden;
    box-shadow:0 1px 4px rgba(18,36,58,.07);display:flex;flex-direction:column}
 .t img{width:100%;height:188px;object-fit:cover;background:#E9EDF2;display:block}
 .sinfoto{height:188px;display:flex;align-items:center;justify-content:center;background:#E9EDF2;
          color:var(--suave);font-size:13px;text-align:center;padding:0 16px}
 .c{padding:12px 14px 14px;flex:1;display:flex;flex-direction:column}
 .ciudad{font-size:17px;font-weight:650}
 .dir{color:var(--suave);font-size:12.5px;margin:1px 0 9px;min-height:32px}
 .n{display:flex;gap:9px;margin-bottom:9px}
 .n div{flex:1;border:1px solid var(--linea);border-radius:8px;padding:6px 8px}
 .n .l{color:var(--suave);font-size:10px;text-transform:uppercase;letter-spacing:.05em}
 .n .v{font-size:16px;font-weight:700;margin-top:1px}
 .barrio .v{color:var(--azul)}
 .oferta .v{color:#1B6E33}
 .et{display:inline-block;padding:2px 8px;border-radius:10px;font-size:11px;color:#fff;
     margin:0 5px 5px 0}
 .pista{font-size:12px;color:var(--suave);margin-bottom:9px}
 .pies{margin-top:auto;display:flex;gap:12px;font-size:12.5px}
 a{color:var(--azul)}
</style></head><body><div class="hoja">
<h1>Terrenos donde construir casas de __RANGO__</h1>
<div class="sub">__N__ candidatos · subastas activas · valor del barrio segun Zillow __CORTE__</div>
<div class="aviso"><b>Esto es un filtro, no una recomendacion de compra.</b> El promedio del codigo
postal mezcla zonas muy distintas: mira siempre la foto antes de seguir. Antes de ofertar hay que
confirmar en el condado que la parcela este vacia, su tamano, el uso permitido y si tiene agua y
alcantarillado. En tax deed el titulo no queda limpio solo: hace falta quiet title, y pueden quedar
gravamenes, servidumbres o reglas de HOA.</div>
<div class="grid">__TARJETAS__</div></div></body></html>
"""


def listado(filas, ruta="terrenos.html", rango="500 a 800 mil dolares", corte=""):
    """Arma un HTML con una tarjeta por terreno (foto aerea incluida) y lo guarda."""
    tarjetas = []
    for r in filas:
        xy = r.get("_xy") or fema.coordenadas(r, buscar=True)
        if xy:
            r["_xy"] = xy
        foto = (f'<img src="{fotos.url_aerea(xy[0], xy[1], 700, 480, config.FOTO_AEREA_GRADOS * 3)}"'
                f' loading="lazy" alt="">' if xy else
                '<div class="sinfoto">Sin direccion para ubicarla:<br>hay que buscarla por numero '
                'de parcela en el condado</div>')
        f = r.get("_fema") or {}
        riesgo = f.get("riesgo") or "sin analizar"
        etiquetas = (f'<span class="et" style="background:{COLOR.get(riesgo, "#546E7A")}">'
                     f'Inundacion: {html.escape(riesgo.lower())}</span>')
        if f.get("zona"):
            etiquetas += f'<span class="et" style="background:#546E7A">zona {html.escape(f["zona"])}</span>'
        direccion = r.get("Property Address") or "(sin direccion)"
        tarjetas.append(f"""<div class="t">{foto}<div class="c">
  <div class="ciudad">{html.escape(r["_zciudad"])}, FL {r["_cp"]}</div>
  <div class="dir">{html.escape(direccion)}<br>{html.escape(A.nombre_corto(r.get("Condado")))} ·
      subasta {r["_fecha"].strftime("%d/%m/%Y") if r.get("_fecha") else "s/f"}</div>
  <div class="n">
    <div class="oferta"><div class="l">Oferta de salida</div><div class="v">{A.fmt_dinero(r["_bid"])}</div></div>
    <div class="barrio"><div class="l">Casa tipica aqui</div><div class="v">${r["_zv"]:,.0f}</div></div>
  </div>
  <div class="pista">{html.escape(r["_pista"])} · valor fiscal
      {A.fmt_dinero(r["_assessed"]) or "no publicado"}</div>
  <div>{etiquetas}</div>
  <div class="pies">
    {'<a href="' + html.escape(r["URL"]) + '" target="_blank">Ficha de la subasta</a>' if r.get("URL") else ''}
    <a href="https://www.google.com/maps/search/?api=1&query={quote_plus(direccion)}"
       target="_blank">Google Maps</a></div>
</div></div>""")
    pagina = (PAGINA.replace("__TARJETAS__", "\n".join(tarjetas))
                    .replace("__RANGO__", rango).replace("__N__", str(len(filas)))
                    .replace("__CORTE__", corte or f"{date.today():%d/%m/%Y}"))
    with open(ruta, "w", encoding="utf-8") as fh:
        fh.write(pagina)
    return os.path.abspath(ruta)


if __name__ == "__main__":
    db.iniciar()
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    abrir = "--abrir" in sys.argv
    minimo = float(a[0]) if a else 500_000
    maximo = float(a[1]) if len(a) > 1 else 800_000
    print(f"Terrenos para construir casas de {minimo:,.0f} a {maximo:,.0f} dolares\n")
    encontrados = buscar(minimo, maximo)
    imprimir(encontrados)
    if abrir:
        corte = next(iter(valores_por_zip().values()), {}).get("fecha", "")
        ruta = listado(encontrados, rango=f"${minimo:,.0f} a ${maximo:,.0f}", corte=corte)
        print("\nlistado:", ruta)
        webbrowser.open("file:///" + ruta.replace("\\", "/"))
