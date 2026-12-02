"""Mapa de propiedades: arma un HTML con Leaflet y lo abre en el navegador.

- Fondo: mapa comun (OpenStreetMap) o satelital (Esri), a eleccion.
- Capa de FEMA: el mapa oficial de zonas de inundacion (servicio publico, sin token).
  Si FEMA esta caido, el mapa sigue andando: los puntos ya vienen con su color.
- Cada propiedad es un icono: casa si tiene construccion, lote si esta vacio,
  y el color indica el riesgo de inundacion.
- El globo de cada propiedad trae una foto aerea del lote.
- Las que ya se revisaron se ven apagadas y se pueden esconder, asi no se vuelve
  a mirar lo mismo. El mapa se guarda siempre en el mismo archivo
  (config.MAPA_HTML), por eso las marcas hechas dentro del mapa no se pierden
  cuando se vuelve a generar.
"""
import json
import os
import webbrowser
from datetime import date

from . import analisis as A, config, fotos

# color por riesgo de FEMA
COLORES = {
    "Imposible construir": "#6A1B9A",
    "Alto": "#C62828",
    "Moderado": "#EF6C00",
    "Bajo": "#2E7D32",
    "Sin datos": "#546E7A",
    "": "#546E7A",
}
FEMA_TILES = ("https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer/export"
              "?bbox={bbox}&bboxSR=3857&imageSR=3857&size=256,256&dpi=96&format=png32"
              "&transparent=true&layers=show:28&f=image")


def _icono(r):
    return "📍"


def _punto(r):
    xy = r.get("_xy")
    if not xy:
        return None
    lon, lat, exacta = xy
    f = r.get("_fema") or {}
    return {
        "lat": lat, "lon": lon, "exacta": bool(exacta),
        "id": A.clave(r),
        "visto": bool(r.get("_visto")),
        "foto": fotos.url_aerea(lon, lat),
        "icono": _icono(r),
        "color": COLORES.get(f.get("riesgo", ""), COLORES[""]),
        "riesgo": f.get("riesgo", "sin analizar"),
        "zona": f.get("zona", ""),
        "estatus": r.get("_estatus") or "",
        "decision": r.get("_decision") or "",
        "motivo": r.get("_motivo") or "",
        "dir": r.get("Property Address") or "(sin direccion)",
        "condado": f'{A.nombre_corto(r.get("Condado"))}, {r.get("Estado", "")}',
        "fecha": r["_fecha"].strftime("%m/%d/%Y") if r.get("_fecha") else "",
        "dias": r.get(A.COL_DIAS, ""),
        "bid": A.fmt_dinero(r.get("_bid")),
        "assessed": A.fmt_dinero(r.get("_assessed")) or "sin dato",
        "ratio": r.get(A.COL_RATIO, ""),
        "uso": "",
        "acres": "",
        "case": r.get("Case Number", ""),
        "parcel": r.get("Parcel ID", ""),
        "url": r.get("URL", ""),
    }


PLANTILLA = """<!doctype html>
<html lang="es"><head><meta charset="utf-8">
<title>Mapa de subastas TaxDeed</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<link rel="stylesheet" href="https://unpkg.com/leaflet.markercluster@1.5.3/dist/MarkerCluster.css">
<link rel="stylesheet" href="https://unpkg.com/leaflet.markercluster@1.5.3/dist/MarkerCluster.Default.css">
<style>
 html,body{margin:0;height:100%;font-family:"Segoe UI",Arial,sans-serif}
 #mapa{height:100%}
 .cab{position:absolute;z-index:1000;top:10px;left:60px;background:#fff;padding:8px 12px;
      border-radius:6px;box-shadow:0 1px 6px rgba(0,0,0,.3);font-size:13px}
 .cab b{color:#0D47A1;font-size:15px}
 .leyenda{background:#fff;padding:8px 10px;border-radius:6px;box-shadow:0 1px 6px rgba(0,0,0,.3);
      font-size:12px;line-height:19px}
 .leyenda i{display:inline-block;width:12px;height:12px;border-radius:50%;margin-right:6px}
 .pin{font-size:20px;text-align:center;line-height:26px;width:28px;height:28px;border-radius:50%;
      border:3px solid;background:#fff;box-shadow:0 1px 4px rgba(0,0,0,.4)}
 .pop{font-size:13px;min-width:230px}
 .pop h3{margin:0 0 4px;font-size:14px;color:#0D47A1}
 .pop table{border-collapse:collapse;width:100%}
 .pop td{padding:1px 4px 1px 0;vertical-align:top}
 .pop td.l{color:#5B6B80;white-space:nowrap}
 .et{display:inline-block;padding:1px 6px;border-radius:9px;color:#fff;font-size:11px}
 .pop img{width:100%;height:120px;object-fit:cover;border-radius:4px;margin-bottom:5px;
      background:#E9EDF2}
 .pin.visto{opacity:.35;filter:grayscale(1)}
 .cab label{display:block;margin-top:5px;color:#12243A;cursor:pointer}
 .btnv{font:inherit;font-size:12px;margin-top:6px;padding:3px 9px;border-radius:6px;
      border:1px solid #0D47A1;background:#0D47A1;color:#fff;cursor:pointer}
</style></head><body>
<div id="mapa"></div>
<div class="cab"><b>__TITULO__</b><br>__SUB__
 <label><input type="checkbox" id="ocultar"> Esconder las que ya revise (<span id="nvistos">0</span>)</label>
</div>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script src="https://unpkg.com/leaflet.markercluster@1.5.3/dist/leaflet.markercluster.js"></script>
<script>
const puntos = __DATOS__;
const mapa = L.map('mapa');
const calles = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}',
   {maxZoom:19, attribution:'Esri'}).addTo(mapa);
const sat = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
   {maxZoom:19, attribution:'Esri'});
const claro = L.tileLayer('https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png',
   {maxZoom:19, attribution:'&copy; OpenStreetMap, &copy; CARTO'});
// capa oficial de zonas de inundacion de FEMA (servicio publico, se arma por tesela)
const femaLayer = new (L.TileLayer.extend({
  getTileUrl: function(c){
    const n = Math.pow(2, c.z), s = 20037508.342789244;
    const x1 = -s + c.x * 2 * s / n,  x2 = -s + (c.x + 1) * 2 * s / n;
    const y1 =  s - (c.y + 1) * 2 * s / n, y2 = s - c.y * 2 * s / n;
    return "__FEMA__".replace('{bbox}', [x1, y1, x2, y2].join(','));
  }}))({opacity:0.45, maxZoom:19, attribution:'FEMA NFHL'});

L.control.layers({'Calles': calles, 'Satelital': sat, 'Claro': claro},
                 {'Zonas de inundacion (FEMA)': femaLayer}, {collapsed:false}).addTo(mapa);

// marcas de "ya revise": las que vienen de la base mas las hechas aqui en el mapa
// (el navegador las recuerda porque el mapa siempre se guarda en el mismo archivo)
let locales;
try { locales = new Set(JSON.parse(localStorage.getItem('taxdeed_vistos') || '[]')); }
catch (e) { locales = new Set(); }
const revisada = p => p.visto || locales.has(p.id);
function guardarLocales(){
  try { localStorage.setItem('taxdeed_vistos', JSON.stringify([...locales])); } catch (e) {}
}

const grupo = L.markerClusterGroup({maxClusterRadius:45, disableClusteringAtZoom:15});
const limites = [];
const marcas = [];
for (const p of puntos) {
  const pin = v => L.divIcon({className:'', iconSize:[28,28], iconAnchor:[14,14],
    html:`<div class="pin${v ? ' visto' : ''}" style="border-color:${p.color}">${p.icono}</div>`});
  const icono = pin(revisada(p));
  const m = L.marker([p.lat, p.lon], {icon:icono, title:p.dir});
  m.p = p; m.pin = pin;
  marcas.push(m);
  const fila = (l, v) => v ? `<tr><td class="l">${l}</td><td>${v}</td></tr>` : '';
  m.bindPopup(`<div class="pop">
    ${p.foto ? `<img src="${p.foto}" alt="" loading="lazy">` : ''}
    <h3>${p.dir}</h3>
    <div>${p.condado} &nbsp; <span class="et" style="background:${p.color}">${p.riesgo}${p.zona ? ' - ' + p.zona : ''}</span></div>
    <table>
    ${fila('Subasta', p.fecha + (p.dias !== '' ? ` (en ${p.dias} dias)` : ''))}
    ${fila('Estatus', p.estatus)}
    ${fila('Oferta', p.bid)}
    ${fila('Assessed', p.assessed)}
    ${fila('Valor/Oferta', p.ratio)}
    ${fila('Uso', p.uso)}
    ${fila('Acres', p.acres)}
    ${fila('Case', p.case)}
    ${fila('Parcel', p.parcel)}
    ${fila('Decision', p.decision ? p.decision + ': ' + p.motivo : '')}
    ${p.exacta ? '' : '<tr><td colspan=2 style="color:#B26A00">Ubicacion aproximada (calle)</td></tr>'}
    </table>
    <div style="margin-top:6px">
      ${p.url ? `<a href="${p.url}" target="_blank">Ver en el sitio</a> &nbsp;` : ''}
      <a href="https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(p.dir)}" target="_blank">Google Maps</a>
      <br><button class="btnv" data-id="${p.id}">${revisada(p) ? 'Ya la revise (quitar)' : 'Marcar: ya la revise'}</button>
    </div></div>`);
  limites.push([p.lat, p.lon]);
}

function pintar(){
  grupo.clearLayers();
  const esconder = document.getElementById('ocultar').checked;
  for (const m of marcas) {
    const v = revisada(m.p);
    m.setIcon(m.pin(v));
    if (!(esconder && v)) grupo.addLayer(m);
  }
  document.getElementById('nvistos').textContent = marcas.filter(m => revisada(m.p)).length;
}
document.getElementById('ocultar').onchange = pintar;
mapa.on('popupopen', ev => {
  const b = ev.popup.getElement().querySelector('.btnv');
  if (!b) return;
  b.onclick = () => {
    const id = b.dataset.id;
    locales.has(id) ? locales.delete(id) : locales.add(id);
    guardarLocales();
    mapa.closePopup();
    pintar();
  };
});
mapa.addLayer(grupo);
pintar();
if (limites.length) { mapa.fitBounds(limites, {padding:[40,40]}); } else { mapa.setView([27.8,-81.7], 7); }

const ley = L.control({position:'bottomright'});
ley.onAdd = function(){
  const d = L.DomUtil.create('div','leyenda');
  d.innerHTML = '<b>Riesgo de inundacion (FEMA)</b><br>' +
    __LEYENDA__ +
    '<br>Apagado = ya revisada';
  return d;
};
ley.addTo(mapa);
</script></body></html>
"""


def construir(filas, ruta=None, titulo="Subastas TaxDeed"):
    """Escribe el HTML del mapa y devuelve (ruta, cuantos puntos)."""
    puntos = [p for p in (_punto(r) for r in filas) if p]
    leyenda = "".join(f'<i style="background:{c}"></i>{n}<br>'
                      for n, c in COLORES.items() if n)
    sub = (f"{len(puntos)} de {len(filas)} propiedades ubicadas &nbsp;|&nbsp; "
           f"generado {date.today():%d/%m/%Y}")
    html = (PLANTILLA.replace("__DATOS__", json.dumps(puntos, ensure_ascii=False))
                     .replace("__TITULO__", titulo)
                     .replace("__SUB__", sub)
                     .replace("__LEYENDA__", json.dumps(leyenda))
                     .replace("__FEMA__", FEMA_TILES))
    ruta = ruta or config.MAPA_HTML        # siempre el mismo archivo: el mapa queda guardado
    with open(ruta, "w", encoding="utf-8") as f:
        f.write(html)
    return os.path.abspath(ruta), len(puntos)


def abrir(filas, titulo="Subastas TaxDeed"):
    ruta, n = construir(filas, titulo=titulo)
    abrir_archivo(ruta)
    return ruta, n


def abrir_archivo(ruta=None):
    """Abre un mapa ya generado (el guardado, sin volver a armarlo)."""
    ruta = os.path.abspath(ruta or config.MAPA_HTML)
    if not os.path.exists(ruta):
        raise FileNotFoundError("todavia no hay un mapa guardado")
    webbrowser.open("file:///" + ruta.replace("\\", "/"))
    return ruta
