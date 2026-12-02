"""Cliente de la API de Regrid (parcelas) con cache en disco.

Cada consulta gasta un "parcel record" del plan, asi que todo lo que se baja
queda guardado en regrid_cache.sqlite y no se vuelve a pedir.
Token: variable de entorno REGRID_TOKEN, o el archivo regrid_token.txt.
"""
import json
import os
import re
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor

import requests

from . import config
from .analisis import nombre_corto, dinero
from .utils import log

BASE = "https://app.regrid.com/api/v2"
_lock = threading.Lock()

# lo que se muestra en la GUI: clave interna -> (campo de Regrid, etiqueta)
CAMPOS = (
    ("uso", "usedesc", "Uso del suelo"),
    ("zonificacion", "zoning_description", "Zonificacion"),
    ("acres", "ll_gisacre", "Acres"),
    ("sqft_lote", "ll_gissqft", "Lote (sqft)"),
    ("anio", "yearbuilt", "Ano de construccion"),
    ("sqft_edificio", "ll_bldg_footprint_sqft", "Edificio (sqft)"),
    ("edificios", "ll_bldg_count", "Edificaciones"),
    ("dormitorios", "num_bedrooms", "Dormitorios"),
    ("banos", "num_bath", "Banos"),
    ("valor_terreno", "landval", "Valor terreno (Regrid)"),
    ("valor_mejoras", "improvval", "Valor mejoras (Regrid)"),
    ("valor_total", "parval", "Valor total (Regrid)"),
    ("ultima_venta", "saledate", "Ultima venta"),
    ("precio_venta", "saleprice", "Precio ultima venta"),
    ("dueno", "owner", "Dueno"),
    ("dueno_direccion", "mailadd", "Correo del dueno"),
    ("riesgo_fema", "fema_nri_risk_rating", "Riesgo FEMA"),
    ("descripcion_legal", "legaldesc", "Legal (Regrid)"),
)


def token():
    t = os.environ.get("REGRID_TOKEN", "").strip()
    if t:
        return t
    try:
        with open(config.REGRID_TOKEN_FILE, encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return ""


def hay_token():
    return bool(token())


def path_condado(estado, condado):
    """('FL', 'Hillsborough Taxdeed') -> '/us/fl/hillsborough'"""
    nombre = re.sub(r"[^a-z0-9]+", "-", nombre_corto(condado).lower()).strip("-")
    return f"/us/{str(estado or '').lower()}/{nombre}"


# ---------------------------------------------------------------- cache
def _con():
    con = sqlite3.connect(config.REGRID_CACHE, timeout=30)
    con.execute("""CREATE TABLE IF NOT EXISTS parcelas (
                     clave TEXT PRIMARY KEY, estatus TEXT, datos TEXT, cuando TEXT)""")
    return con


def _leer_cache(clave):
    with _lock, _con() as con:
        fila = con.execute("SELECT estatus, datos FROM parcelas WHERE clave=?", (clave,)).fetchone()
    if not fila:
        return None
    return {"_estatus": fila[0], **(json.loads(fila[1]) if fila[1] else {})}


def _guardar_cache(clave, estatus, datos):
    with _lock, _con() as con:
        con.execute("INSERT OR REPLACE INTO parcelas VALUES (?,?,?,datetime('now'))",
                    (clave, estatus, json.dumps(datos, ensure_ascii=False)))


def en_cache(fila):
    return _leer_cache(_clave(fila)) is not None


def _clave(fila):
    return f'{fila.get("Estado")}|{nombre_corto(fila.get("Condado"))}|{fila.get("Parcel ID")}'


# ---------------------------------------------------------------- API
def _pedir(ruta, params, tok, timeout=30):
    params = dict(params, token=tok)
    r = requests.get(BASE + ruta, params=params, timeout=timeout)
    try:
        js = r.json()
    except Exception:
        return r.status_code, {}
    return r.status_code, js


def _campos_de(js):
    feats = (js.get("parcels") or {}).get("features") or []
    if not feats:
        return None
    return feats[0]["properties"]


def _extraer(props):
    f = props.get("fields", {})
    datos = {}
    for clave, campo, _ in CAMPOS:
        v = f.get(campo)
        datos[clave] = "" if v is None else v
    datos["path"] = f.get("path") or props.get("path", "")
    datos["url"] = f"https://app.regrid.com{datos['path']}" if datos["path"] else ""
    datos["lat"], datos["lon"] = f.get("lat", ""), f.get("lon", "")
    datos["direccion"] = f.get("address", "")
    # dueno ausente: la correspondencia va a otra ciudad o estado que el inmueble
    ciudad, estado = (f.get("mail_city") or "").upper(), (f.get("mail_state2") or "").upper()
    s_ciudad, s_estado = (f.get("scity") or "").upper(), (f.get("state2") or "").upper()
    datos["dueno_ausente"] = bool(estado and s_estado and
                                  (estado != s_estado or (ciudad and ciudad != s_ciudad)))
    datos["lote_vacio"] = not bool(f.get("yearbuilt") or f.get("ll_bldg_count"))
    return datos


def consultar(fila, tok=None, forzar=False):
    """Busca una propiedad en Regrid (por Parcel ID, y si falla por direccion).

    Devuelve un dict con los datos + '_estatus' (ok / sin datos / sin acceso / error).
    Guarda en cache tanto los aciertos como los fallos, para no volver a gastar.
    """
    clave = _clave(fila)
    if not forzar:
        guardado = _leer_cache(clave)
        if guardado:
            return guardado
    tok = tok or token()
    if not tok:
        return {"_estatus": "sin token"}

    ruta = path_condado(fila.get("Estado"), fila.get("Condado"))
    parcel = str(fila.get("Parcel ID") or "").strip()
    intentos = []
    if parcel:
        intentos.append(("/parcels/apn", {"parcelnumb": parcel, "path": ruta, "limit": 1,
                                          "return_geometry": "false"}))
    if fila.get("Property Address"):
        intentos.append(("/parcels/address", {"query": fila["Property Address"], "path": ruta,
                                              "limit": 1, "return_geometry": "false"}))
    estatus, datos = "sin datos", {}
    for endpoint, params in intentos:
        try:
            codigo, js = _pedir(endpoint, params, tok)
        except Exception as e:
            log(f"  [regrid] {parcel}: {e}")
            return {"_estatus": "error"}                      # no se cachea: puede ser la red
        if codigo == 403:            # no se cachea: depende del plan, y el plan cambia
            return {"_estatus": "sin acceso", "_mensaje": js.get("message", "")}
        if codigo == 401:
            return {"_estatus": "token invalido", "_mensaje": js.get("message", "")}
        if codigo != 200:
            return {"_estatus": "error", "_mensaje": js.get("message", str(codigo))}
        props = _campos_de(js)
        if props:
            datos, estatus = _extraer(props), "ok"
            break
    _guardar_cache(clave, estatus, datos)
    return {"_estatus": estatus, **datos}


def consultar_varias(filas, progreso=None, workers=None, forzar=False, control=None):
    """Consulta en paralelo. progreso(hechas, total, fila, datos) se llama por cada una."""
    tok = token()
    total = len(filas)
    hechas = [0]
    resultados = {}

    def una(fila):
        datos = consultar(fila, tok, forzar)
        with _lock:
            hechas[0] += 1
            n = hechas[0]
        resultados[_clave(fila)] = datos
        if progreso:
            try:
                progreso(n, total, fila, datos)
            except Exception:
                pass
        return datos

    with ThreadPoolExecutor(max_workers=workers or config.REGRID_WORKERS) as ex:
        for fila, datos in zip(filas, ex.map(una, filas)):
            fila["_regrid"] = datos
            if control and control.detenido:
                break
    return resultados


def uso(fila):
    """Datos de Regrid ya pegados a la fila (o None)."""
    d = fila.get("_regrid")
    return d if d and d.get("_estatus") == "ok" else None


def usar_cache(filas):
    """Pega a cada fila lo que ya este en cache, sin pedir nada a la API."""
    n = 0
    for r in filas:
        if "_regrid" not in r:
            d = _leer_cache(_clave(r))
            if d:
                r["_regrid"] = d
                n += 1
    return n
