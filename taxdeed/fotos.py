"""Fotos de la propiedad para el mapa y la ficha tecnica.

Tres fuentes, de mejor a peor:

1. Street View de Google: la foto de la casa desde la calle (lo que un cliente
   espera ver). Necesita una llave gratuita de Google, en streetview_key.txt
   o en la variable de entorno GOOGLE_STREETVIEW_KEY.
2. Mapillary: fotos de calle hechas por la gente, con token gratuito
   (mapillary_token.txt o MAPILLARY_TOKEN). Cubre menos calles que Google.
3. Foto aerea de Esri (satelital): gratis y sin llave, siempre disponible.
   Se ve el techo y el lote, no la fachada.

Sin ninguna llave el programa igual funciona: muestra la foto aerea.
"""
import base64
import os
import threading

import requests

from . import config
from .utils import log

STREETVIEW = "https://maps.googleapis.com/maps/api/streetview"
STREETVIEW_META = STREETVIEW + "/metadata"
MAPILLARY = "https://graph.mapillary.com/images"
AEREA = ("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/export"
         "?bbox={bbox}&bboxSR=4326&imageSR=3857&size={w},{h}&format=jpg&f=image")

_sesion = threading.local()
_llaves = {}


def _http():
    if not hasattr(_sesion, "s"):
        _sesion.s = requests.Session()
        _sesion.s.headers["User-Agent"] = "TaxDeedScraper/1.0"
    return _sesion.s


def _llave(archivo, variable):
    """Lee la llave del archivo o de la variable de entorno (y la recuerda)."""
    if variable in _llaves:
        return _llaves[variable]
    valor = (os.environ.get(variable) or "").strip()
    if not valor:
        try:
            with open(archivo, encoding="utf-8") as f:
                valor = f.read().strip()
        except OSError:
            valor = ""
    _llaves[variable] = valor
    return valor


def hay_streetview():
    return bool(_llave(config.STREETVIEW_KEY_FILE, "GOOGLE_STREETVIEW_KEY"))


def hay_mapillary():
    return bool(_llave(config.MAPILLARY_TOKEN_FILE, "MAPILLARY_TOKEN"))


# ---------------------------------------------------------------- fuentes
def url_aerea(lon, lat, ancho=None, alto=None, zoom=None):
    """Foto aerea centrada en el punto. zoom mas chico = se ve mas terreno."""
    ancho = ancho or config.FOTO_ANCHO
    alto = alto or config.FOTO_ALTO
    d = zoom or config.FOTO_AEREA_GRADOS            # medio lado de la caja, en grados
    dx = d * (ancho / max(alto, 1))
    bbox = f"{lon - dx},{lat - d},{lon + dx},{lat + d}"
    return AEREA.format(bbox=bbox, w=ancho, h=alto)


def url_streetview(direccion=None, lon=None, lat=None, ancho=None, alto=None):
    """Foto desde la calle, o None si no hay llave o no hay foto de ese lugar."""
    llave = _llave(config.STREETVIEW_KEY_FILE, "GOOGLE_STREETVIEW_KEY")
    if not llave:
        return None
    lugar = {"location": direccion} if direccion else (
        {"location": f"{lat},{lon}"} if lat is not None else None)
    if not lugar:
        return None
    try:                        # consultar si existe foto no cuesta nada (metadata es gratis)
        js = _http().get(STREETVIEW_META, params={**lugar, "key": llave}, timeout=25).json()
        if js.get("status") != "OK":
            return None
    except Exception as e:
        log(f"  [fotos] streetview: {e}")
        return None
    return (f"{STREETVIEW}?size={ancho or config.FOTO_ANCHO}x{alto or config.FOTO_ALTO}"
            f"&fov=80&pitch=8&source=outdoor"
            f"&location={requests.utils.quote(lugar['location'])}&key={llave}")


def url_mapillary(lon, lat):
    """Foto de calle de Mapillary mas cercana al punto, o None."""
    token = _llave(config.MAPILLARY_TOKEN_FILE, "MAPILLARY_TOKEN")
    if not token or lon is None:
        return None
    try:
        js = _http().get(MAPILLARY, params={
            "fields": "id,thumb_1024_url", "closeto": f"{lon},{lat}",
            "radius": config.MAPILLARY_RADIO, "limit": 1,
            "access_token": token}, timeout=25).json()
        datos = js.get("data") or []
        return datos[0].get("thumb_1024_url") if datos else None
    except Exception as e:
        log(f"  [fotos] mapillary: {e}")
        return None


# ---------------------------------------------------------------- por propiedad
def candidatas(fila, xy=None):
    """[{'tipo','titulo','url'}] con las fotos disponibles de una propiedad."""
    direccion = (fila.get("Property Address") or "").strip()
    xy = xy or fila.get("_xy")
    lon = lat = None
    if xy:
        lon, lat = xy[0], xy[1]
    fotos = []
    u = url_streetview(direccion or None, lon, lat)
    if u:
        fotos.append({"tipo": "calle", "titulo": "Vista desde la calle", "url": u})
    if lon is not None:
        u = url_mapillary(lon, lat)
        if u:
            fotos.append({"tipo": "mapillary", "titulo": "Foto de la calle", "url": u})
        fotos.append({"tipo": "aerea", "titulo": "Vista aerea (cerca)",
                      "url": url_aerea(lon, lat)})
        fotos.append({"tipo": "lote", "titulo": "Vista aerea (el lote y la cuadra)",
                      "url": url_aerea(lon, lat, zoom=config.FOTO_AEREA_GRADOS * 4)})
    return fotos


def a_data_uri(url):
    """Baja la imagen y la vuelve texto, para que la ficha se vea sin internet
    (y para no dejar la llave de Google escrita en el archivo)."""
    try:
        r = _http().get(url, timeout=40)
        if r.status_code != 200 or not r.headers.get("content-type", "").startswith("image"):
            return None
        tipo = r.headers["content-type"].split(";")[0]
        return f"data:{tipo};base64," + base64.b64encode(r.content).decode()
    except Exception as e:
        log(f"  [fotos] bajando: {e}")
        return None


def para_ficha(fila, xy=None, incrustar=True):
    """Fotos listas para la ficha tecnica: [{'titulo','src'}]."""
    out = []
    for f in candidatas(fila, xy):
        src = a_data_uri(f["url"]) if incrustar else f["url"]
        if src:
            out.append({"titulo": f["titulo"], "src": src, "tipo": f["tipo"]})
    return out
