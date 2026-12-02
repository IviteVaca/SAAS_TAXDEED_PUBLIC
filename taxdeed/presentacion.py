"""Presentacion de un lote para mostrarle a un cliente.

Arma una pagina con el mapa satelital, la parcela marcada, las casas vecinas con
su valor segun el condado, la puja inicial y los datos de la subasta.

Todo sale de fuentes oficiales y gratuitas:
  - catastro de Florida (Department of Revenue): parcela, uso, valor, superficie
  - imagen satelital de Esri
  - zona de inundacion de FEMA

    python -m taxdeed.presentacion 254622T4011130060 --bid 11207.33 \
        --fecha "27/10/2026 10:00 AM ET" --caso 2026000570 \
        --url https://lee.realtaxdeed.com/index.cfm?zaction=auction&zmethod=details&AID=1517992
"""
import html
import json
import os
import statistics as st
import sys
import webbrowser

import requests

from . import fema

CATASTRO = ("https://services9.arcgis.com/Gh9awoU677aKree0/arcgis/rest/services/"
            "Florida_Statewide_Cadastral/FeatureServer/0/query")
CAMPOS = ("PARCEL_ID,DOR_UC,JV,LND_VAL,LND_SQFOOT,NO_BULDNG,TOT_LVG_AR,ACT_YR_BLT,"
          "OWN_NAME,PHY_ADDR1,PHY_CITY,PHY_ZIPCD,SALE_PRC1,SALE_YR1,QUAL_CD1,VI_CD1,"
          "S_LEGAL,ASMNT_YR")
VACANTE, CASA = "000", "001"          # codigos de uso del Department of Revenue
VENTA_BUENA = "01"                    # el resto son traspasos que no son de mercado


def _consultar(**params):
    p = {"outFields": CAMPOS, "f": "json", "returnGeometry": "true", "outSR": 4326}
    p.update(params)
    r = requests.get(CATASTRO, params=p, timeout=120).json()
    if "error" in r:
        raise RuntimeError(r["error"].get("message", "error en el catastro"))
    return [{**f["attributes"], "rings": f.get("geometry", {}).get("rings")}
            for f in r.get("features", [])]


def parcela(parcel_id):
    """Datos oficiales de una parcela por su numero (sin guiones)."""
    pid = parcel_id.replace("-", "").replace(".", "").upper()
    fs = _consultar(where=f"PARCEL_ID='{pid}'")
    if not fs:
        raise SystemExit(f"no se encontro la parcela {pid} en el catastro de Florida")
    return fs[0]


def centro(rings):
    pts = rings[0]
    return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)


def vecinos(lon, lat, grados=0.0016):
    """Parcelas alrededor (unos 170 m a la redonda)."""
    caja = f"{lon - grados},{lat - grados},{lon + grados},{lat + grados}"
    return _consultar(geometry=caja, geometryType="esriGeometryEnvelope", inSR=4326,
                      spatialRel="esriSpatialRelIntersects")


def resumen_vecindario(fs, pid):
    casas = [p for p in fs if p["NO_BULDNG"] and p["DOR_UC"] == CASA and p["PARCEL_ID"] != pid]
    lotes = [p for p in fs if not p["NO_BULDNG"] and p["DOR_UC"] == VACANTE
             and p["PARCEL_ID"] != pid]
    r = {"casas": casas, "lotes": lotes, "n_casas": len(casas), "n_lotes": len(lotes)}
    if casas:
        jv = [c["JV"] for c in casas]
        sup = [c["TOT_LVG_AR"] for c in casas if c["TOT_LVG_AR"]]
        anios = [c["ACT_YR_BLT"] for c in casas if c["ACT_YR_BLT"] > 1900]
        r.update(mediana=st.median(jv), maximo=max(jv), minimo=min(jv),
                 sup_mediana=st.median(sup) if sup else 0,
                 anio_min=min(anios) if anios else 0, anio_max=max(anios) if anios else 0)
    if lotes:
        r["lote_mediana"] = st.median([l["JV"] for l in lotes])
    return r


PAGINA = """<!doctype html>
<html lang="es"><head><meta charset="utf-8"><title>__TITULO__</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<style>
 :root{--tinta:#10202F;--suave:#6B7A8D;--linea:#DFE5EC;--oro:#B8860B;--verde:#1B6E33;
       --azul:#0D47A1;--fondo:#F2F4F7}
 *{box-sizing:border-box}
 body{margin:0;background:var(--fondo);color:var(--tinta);
      font:15px/1.5 "Segoe UI",Helvetica,Arial,sans-serif}
 .hoja{max-width:1080px;margin:0 auto;background:#fff;padding:34px 38px 46px;
       box-shadow:0 2px 14px rgba(16,32,47,.09)}
 header{border-bottom:3px solid var(--oro);padding-bottom:16px;margin-bottom:22px}
 .et{color:var(--oro);font-size:12px;letter-spacing:.18em;text-transform:uppercase;
     font-weight:700}
 h1{font-size:33px;margin:4px 0 2px;letter-spacing:-.4px}
 .lugar{color:var(--suave);font-size:16px}
 .cifras{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin-bottom:24px}
 .c{border:1px solid var(--linea);border-radius:11px;padding:15px 17px}
 .c.destacada{background:#F3F9F4;border-color:#BBD9C2}
 .c .l{color:var(--suave);font-size:11px;letter-spacing:.08em;text-transform:uppercase;
       font-weight:600}
 .c .v{font-size:29px;font-weight:700;margin-top:3px;letter-spacing:-.5px}
 .c.destacada .v{color:var(--verde)}
 .c .n{color:var(--suave);font-size:12px;margin-top:2px}
 h2{font-size:14px;letter-spacing:.1em;text-transform:uppercase;color:var(--oro);
    margin:30px 0 12px;padding-bottom:6px;border-bottom:1px solid var(--linea)}
 #mapa{height:470px;border-radius:11px;border:1px solid var(--linea)}
 .pie{color:var(--suave);font-size:12.5px;margin-top:8px}
 .leyenda span{display:inline-block;margin-right:16px;font-size:12.5px}
 .leyenda i{display:inline-block;width:13px;height:13px;border-radius:3px;margin-right:5px;
            vertical-align:-2px;border:2px solid}
 table{border-collapse:collapse;width:100%;font-size:14px}
 th{text-align:left;color:var(--suave);font-size:11px;letter-spacing:.07em;
    text-transform:uppercase;padding:0 10px 7px 0;border-bottom:1px solid var(--linea)}
 td{padding:7px 10px 7px 0;border-bottom:1px solid #F0F3F7}
 td.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
 .dos{display:grid;grid-template-columns:1fr 1fr;gap:26px}
 dl{margin:0}
 dt{color:var(--suave);font-size:11px;letter-spacing:.07em;text-transform:uppercase;
    margin-top:11px;font-weight:600}
 dd{margin:1px 0 0}
 .nota{background:#FFFBF0;border:1px solid #EFE0B8;border-radius:9px;padding:13px 16px;
       font-size:13.5px;margin-top:10px}
 .nota b{color:#8A6400}
 .marca{position:absolute;z-index:500;background:rgba(255,255,255,.93);padding:4px 9px;
        border-radius:5px;font-size:12px;font-weight:600}
 .lab{background:rgba(16,32,47,.78);color:#fff;border:0;border-radius:4px;padding:1px 5px;
      font-size:11px;font-weight:600;white-space:nowrap;box-shadow:none}
 .lab:before{display:none}
 .lote-lab{background:var(--oro);font-size:12px;padding:2px 7px}
 footer{margin-top:30px;padding-top:14px;border-top:1px solid var(--linea);
        color:var(--suave);font-size:12px}
 @media print{
   body{background:#fff}
   .hoja{box-shadow:none;max-width:none;padding:0}
   #mapa{height:420px}
 }
</style></head><body><div class="hoja">
<header>
  <div class="et">__ETIQUETA__</div>
  <h1>__DIRECCION__</h1>
  <div class="lugar">__LUGAR__</div>
</header>

<div class="cifras">
  <div class="c destacada"><div class="l">La puja arranca en</div><div class="v">__BID__</div>
    <div class="n">__BID_NOTA__</div></div>
  <div class="c"><div class="l">Valor del lote segun el condado</div><div class="v">__JV__</div>
    <div class="n">tasacion oficial __ANIO__</div></div>
  <div class="c"><div class="l">Tamano del lote</div><div class="v">__SF__</div>
    <div class="n">__ACRES__</div></div>
</div>

<h2>El lote y sus vecinos</h2>
<div id="mapa"></div>
<div class="leyenda" style="margin-top:9px">
  <span><i style="border-color:#B8860B;background:rgba(184,134,11,.35)"></i>El lote en subasta</span>
  <span><i style="border-color:#1B6E33;background:rgba(27,110,51,.18)"></i>Casas construidas</span>
  <span><i style="border-color:#5B6B80;background:rgba(91,107,128,.12)"></i>Lotes sin construir</span>
</div>
<div class="pie">Imagen satelital de Esri. Los limites de parcela y los valores son del catastro
  del Departamento de Revenue de Florida (tasacion __ANIO__).</div>

<h2>Las casas de al lado</h2>
__RESUMEN_VECINDARIO__
<table><thead><tr><th>Direccion</th><th class="n">Valor segun el condado</th>
  <th class="n">Construido</th><th class="n">Ano</th></tr></thead><tbody>__TABLA__</tbody></table>
__VENTAS__

<div class="dos">
 <div><h2>El lote</h2><dl>__DATOS_LOTE__</dl></div>
 <div><h2>La subasta</h2><dl>__DATOS_SUBASTA__</dl></div>
</div>

<h2>Para tener en cuenta</h2>
<div class="nota">__AVISOS__</div>

<footer>__PIE__</footer>
</div>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script>
const D = __DATOS__;
const mapa = L.map('mapa', {scrollWheelZoom:false});
L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
  {maxZoom:20, attribution:'Esri'}).addTo(mapa);
const aXY = anillos => anillos.map(a => a.map(p => [p[1], p[0]]));
for (const v of D.vecinos) {
  const casa = v.casa;
  const poly = L.polygon(aXY(v.rings), {
    color: casa ? '#1B6E33' : '#5B6B80', weight: casa ? 2 : 1.4,
    fillColor: casa ? '#1B6E33' : '#5B6B80', fillOpacity: casa ? .18 : .10}).addTo(mapa);
  if (v.etiqueta) poly.bindTooltip(v.etiqueta, {permanent:true, direction:'center',
      className:'lab', opacity:1});
  poly.bindPopup(`<b>${v.dir || 'sin direccion'}</b><br>${v.detalle}`);
}
const lote = L.polygon(aXY(D.lote.rings), {color:'#B8860B', weight:4,
  fillColor:'#B8860B', fillOpacity:.35}).addTo(mapa);
lote.bindTooltip(D.lote.etiqueta, {permanent:true, direction:'center',
  className:'lab lote-lab', opacity:1});
mapa.fitBounds(lote.getBounds().pad(D.pad));
</script></body></html>
"""


def dinero(n):
    return f"${n:,.0f}" if n else "-"


def construir(parcel_id, bid=None, fecha="", caso="", url="", condado="", ruta=None,
              etiqueta="Lote para construir", zoom=2.6, max_etiquetas=9):
    p = parcela(parcel_id)
    lon, lat = centro(p["rings"])
    cerca = vecinos(lon, lat)
    v = resumen_vecindario(cerca, p["PARCEL_ID"])
    zona = fema.consultar({"Estado": "FL", "Condado": condado, "Parcel ID": parcel_id,
                           "Property Address": f'{p["PHY_ADDR1"]} {p["PHY_CITY"]}, FL '
                                               f'{p["PHY_ZIPCD"]}'})

    # --- mapa: el lote mas las parcelas de alrededor, las casas con su valor
    destacadas = sorted(v["casas"], key=lambda c: -c["JV"])[:max_etiquetas]
    ids_destacadas = {c["PARCEL_ID"] for c in destacadas}
    vecinas = []
    for c in cerca:
        if c["PARCEL_ID"] == p["PARCEL_ID"] or not c.get("rings"):
            continue
        casa = bool(c["NO_BULDNG"]) and c["DOR_UC"] == CASA
        detalle = (f'{dinero(c["JV"])} · {c["TOT_LVG_AR"]:,} sf construidos · {c["ACT_YR_BLT"]}'
                   if casa else f'lote sin construir · {dinero(c["JV"])}')
        vecinas.append({"rings": c["rings"], "casa": casa, "dir": c["PHY_ADDR1"],
                        "detalle": detalle,
                        "etiqueta": dinero(c["JV"]) if c["PARCEL_ID"] in ids_destacadas else ""})
    datos = {"lote": {"rings": p["rings"], "etiqueta": "EL LOTE"},
             "vecinos": vecinas, "pad": zoom}

    tabla = "".join(
        f'<tr><td>{html.escape(c["PHY_ADDR1"] or "")}</td>'
        f'<td class="n">{dinero(c["JV"])}</td>'
        f'<td class="n">{c["TOT_LVG_AR"]:,} sf</td>'
        f'<td class="n">{c["ACT_YR_BLT"] or "-"}</td></tr>'
        for c in sorted(v["casas"], key=lambda c: -c["JV"])[:12])

    if v.get("mediana"):
        resumen = (f'<p>Alrededor de este lote hay <b>{v["n_casas"]} casas unifamiliares</b>. '
                   f'El condado las tasa en <b>{dinero(v["mediana"])} de mediana</b>, y la mas '
                   f'alta llega a <b>{dinero(v["maximo"])}</b>. Son casas de '
                   f'{v["sup_mediana"]:,.0f} pies cuadrados de mediana, construidas entre '
                   f'{v["anio_min"]} y {v["anio_max"]}.</p>')
        if v.get("lote_mediana"):
            resumen += (f'<p>Los otros <b>{v["n_lotes"]} lotes sin construir</b> de la zona estan '
                        f'tasados en {dinero(v["lote_mediana"])} de mediana.</p>')
    else:
        resumen = "<p>No se encontraron casas con datos en el entorno inmediato.</p>"

    # solo ventas calificadas: las demas son herencias, correcciones y traspasos de $100
    ventas = [c for c in cerca if c.get("SALE_YR1", 0) >= 2022
              and (c.get("QUAL_CD1") or "").strip() == VENTA_BUENA]
    bloque_ventas = ""
    if ventas:
        filas = "".join(f'<tr><td>{html.escape(c["PHY_ADDR1"] or "")}</td>'
                        f'<td class="n">{dinero(c["SALE_PRC1"])}</td>'
                        f'<td class="n">{c["SALE_YR1"]}</td>'
                        f'<td class="n">{"con casa" if (c.get("VI_CD1") or "I").strip() == "I" else "lote"}</td></tr>'
                        for c in sorted(ventas, key=lambda c: -c["SALE_YR1"])[:6])
        bloque_ventas = ('<h2>Ventas recientes en la misma zona</h2>'
                         '<table><thead><tr><th>Direccion</th><th class="n">Precio</th>'
                         '<th class="n">Ano</th><th class="n">Tipo</th></tr></thead>'
                         f'<tbody>{filas}</tbody></table>')

    sf = p["LND_SQFOOT"] or 0
    vacante = not p["NO_BULDNG"] and p["DOR_UC"] == VACANTE
    datos_lote = (
        f'<dt>Numero de parcela</dt><dd>{html.escape(parcel_id)}</dd>'
        f'<dt>Estado del terreno</dt><dd>'
        f'{"Sin construir, uso residencial" if vacante else "Con construccion"} '
        f'(catastro del condado)</dd>'
        f'<dt>Descripcion legal</dt><dd>{html.escape(p["S_LEGAL"] or "-")}</dd>'
        f'<dt>Zona de inundacion (FEMA)</dt><dd>Zona {zona.get("zona", "-")}'
        f'{" · cota base " + str(zona["bfe"]) + " pies" if zona.get("bfe") else ""}</dd>')
    datos_subasta = (
        f'<dt>Cuando</dt><dd>{html.escape(fecha) or "-"}</dd>'
        f'<dt>Puja inicial</dt><dd>{dinero(bid)}</dd>'
        f'<dt>Numero de caso</dt><dd>{html.escape(caso) or "-"}</dd>'
        f'<dt>Donde</dt><dd>{"<a href=\'" + html.escape(url) + "\' target=_blank>ficha oficial de la subasta</a>" if url else "-"}</dd>'
        f'<dt>Verificar en</dt><dd>catastro del condado y oficina del Property Appraiser</dd>')

    avisos = (
        "<b>Es una subasta de tax deed, no una compraventa comun.</b> El titulo no queda limpio "
        "por si solo: despues de ganar hay que hacer el proceso de <i>quiet title</i> para poder "
        "asegurarlo y revenderlo sin problemas. Puede haber gravamenes, servidumbres o reglas de "
        "la ciudad y de la asociacion que sigan vigentes."
        "<br><br><b>Antes de ofertar</b> hay que confirmar con la ciudad y el condado que se puede "
        "construir, que servicios llegan al lote (agua, alcantarillado o pozo y septico) y que "
        "retiros y altura exige la normativa.")
    if zona.get("zona", "").startswith(("A", "V")):
        avisos += (f'<br><br><b>Zona de inundacion {zona["zona"]}.</b> Es zona especial de '
                   f'inundacion: el seguro es obligatorio con hipoteca y la casa se construye '
                   f'elevada sobre la cota base'
                   f'{" de " + str(zona["bfe"]) + " pies" if zona.get("bfe") else ""}. '
                   f'Las casas vecinas estan en la misma zona.')

    lugar = f'{p["PHY_CITY"]}, Florida {p["PHY_ZIPCD"]}'
    bid_nota = (f'{dinero(p["JV"]) } es lo que el condado dice que vale el lote'
                if p["JV"] else "oferta minima de la subasta")
    pagina = (PAGINA
              .replace("__TITULO__", f'{p["PHY_ADDR1"]} - {p["PHY_CITY"]}')
              .replace("__ETIQUETA__", html.escape(etiqueta))
              .replace("__DIRECCION__", html.escape(p["PHY_ADDR1"] or parcel_id))
              .replace("__LUGAR__", html.escape(lugar))
              .replace("__BID_NOTA__", bid_nota)
              .replace("__BID__", dinero(bid))
              .replace("__JV__", dinero(p["JV"]))
              .replace("__ANIO__", str(p["ASMNT_YR"]))
              .replace("__SF__", f"{sf:,} sf")
              .replace("__ACRES__", f"{sf / 43560:.2f} acres")
              .replace("__RESUMEN_VECINDARIO__", resumen)
              .replace("__TABLA__", tabla)
              .replace("__VENTAS__", bloque_ventas)
              .replace("__DATOS_LOTE__", datos_lote)
              .replace("__DATOS_SUBASTA__", datos_subasta)
              .replace("__AVISOS__", avisos)
              .replace("__PIE__", "Informacion de fuentes publicas: catastro del Departamento de "
                                  "Revenue de Florida, FEMA e imagen satelital de Esri. "
                                  "No constituye tasacion ni asesoria de inversion.")
              .replace("__DATOS__", json.dumps(datos)))
    ruta = ruta or f"presentacion_{p['PARCEL_ID']}.html"
    with open(ruta, "w", encoding="utf-8") as f:
        f.write(pagina)
    return os.path.abspath(ruta), p, v


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a:
        raise SystemExit(__doc__)
    op = {"bid": None, "fecha": "", "caso": "", "url": "", "condado": ""}
    i = 1
    while i < len(a):
        if a[i].startswith("--") and i + 1 < len(a):
            op[a[i][2:]] = a[i + 1]
            i += 2
        else:
            i += 1
    ruta, p, v = construir(a[0], bid=float(op["bid"]) if op["bid"] else None,
                           fecha=op["fecha"], caso=op["caso"], url=op["url"],
                           condado=op["condado"])
    print(ruta)
    webbrowser.open("file:///" + ruta.replace("\\", "/"))
