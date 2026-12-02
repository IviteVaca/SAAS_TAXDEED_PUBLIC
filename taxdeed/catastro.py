
"""Catastro oficial de Florida (Department of Revenue): parcela, vecinos y valor comercial.

Fuente publica y gratis con los ~11
millones de parcelas del estado. Por cada parcela da el uso del suelo, el valor
del condado, la superficie construida, el ano, el tamano del lote y la ultima
venta (con su codigo de si fue venta de mercado o no).

Lo consultado queda en catastro_cache.sqlite: el servicio es lento y las
tasaciones cambian una vez por ano.

    from taxdeed import catastro
    p = catastro.parcela_de(fila)            # la parcela de una propiedad de la base
    v = catastro.vecinos(p["lon"], p["lat"])
    catastro.valor_comercial(p, v)
"""
import json
import re
import sqlite3
import statistics as st
import threading

import requests

from . import config, fema

URL = ("https://services9.arcgis.com/Gh9awoU677aKree0/arcgis/rest/services/"
       "Florida_Statewide_Cadastral/FeatureServer/0/query")
CAMPOS = ("PARCEL_ID,DOR_UC,JV,LND_VAL,LND_SQFOOT,NO_BULDNG,TOT_LVG_AR,ACT_YR_BLT,"
          "OWN_NAME,PHY_ADDR1,PHY_CITY,PHY_ZIPCD,SALE_PRC1,SALE_YR1,QUAL_CD1,VI_CD1,"
          "S_LEGAL,ASMNT_YR")
from . import config as _cfg
CACHE = _cfg.ruta("catastro_cache.sqlite")

# codigos de uso del Department of Revenue que importan aca
VACANTE, CASA, MOVIL, CONDO = "000", "001", "002", "004"
USOS = {"000": "lote residencial vacio", "001": "casa unifamiliar", "002": "casa movil",
        "003": "multifamiliar (10+)", "004": "condominio", "008": "multifamiliar (<10)",
        "010": "lote comercial vacio", "039": "hotel / residencias de resort"}
VENTA_DE_MERCADO = "01"         # el resto son herencias, correcciones, traspasos de $100
# el valor del condado en Florida descuenta ~15% por costo de venta (art. 193.011(8)),
# asi que el mercado ronda valor del condado / 0.85
AJUSTE_JV = 0.85

_lock = threading.Lock()
_sesion = threading.local()


def _http():
    if not hasattr(_sesion, "s"):
        _sesion.s = requests.Session()
    return _sesion.s


def _consultar(**params):
    p = {"outFields": CAMPOS, "f": "json", "returnGeometry": "true", "outSR": 4326}
    p.update(params)
    r = _http().get(URL, params=p, timeout=150).json()
    if "error" in r:
        raise RuntimeError(r["error"].get("message", "error en el catastro"))
    out = []
    for f in r.get("features", []):
        a = dict(f["attributes"])
        rings = (f.get("geometry") or {}).get("rings")
        if rings:
            pts = rings[0]
            a["lon"] = sum(x[0] for x in pts) / len(pts)
            a["lat"] = sum(x[1] for x in pts) / len(pts)
        a["rings"] = rings
        out.append(a)
    return out


# ---------------------------------------------------------------- cache
def _con():
    con = sqlite3.connect(CACHE, timeout=30)
    con.execute("CREATE TABLE IF NOT EXISTS parcelas (clave TEXT PRIMARY KEY, datos TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS vecinos (clave TEXT PRIMARY KEY, datos TEXT)")
    return con


def _leer(tabla, clave):
    with _lock, _con() as con:
        f = con.execute(f"SELECT datos FROM {tabla} WHERE clave=?", (clave,)).fetchone()
    return json.loads(f[0]) if f else None


def _guardar(tabla, clave, datos):
    with _lock, _con() as con:
        con.execute(f"INSERT OR REPLACE INTO {tabla} VALUES (?,?)",
                    (clave, json.dumps(datos)))


# ---------------------------------------------------------------- parcela
def normalizar(pid):
    return re.sub(r"[^0-9A-Z]", "", (pid or "").upper())


# numero de condado del Department of Revenue (orden alfabetico, 11 a 77). Sin esto
# un folio de Hillsborough puede coincidir con una parcela de Duval: los numeros se
# repiten entre condados.
CONDADOS = {
    "alachua": 11, "baker": 12, "bay": 13, "bradford": 14, "brevard": 15, "broward": 16,
    "calhoun": 17, "charlotte": 18, "citrus": 19, "clay": 20, "collier": 21, "columbia": 22,
    "miami-dade": 23, "miamidade": 23, "dade": 23, "desoto": 24, "dixie": 25, "duval": 26,
    "escambia": 27, "flagler": 28, "franklin": 29, "gadsden": 30, "gilchrist": 31,
    "glades": 32, "gulf": 33, "hamilton": 34, "hardee": 35, "hendry": 36, "hernando": 37,
    "highlands": 38, "hillsborough": 39, "holmes": 40, "indian river": 41, "jackson": 42,
    "jefferson": 43, "lafayette": 44, "lake": 45, "lee": 46, "leon": 47, "levy": 48,
    "liberty": 49, "madison": 50, "manatee": 51, "marion": 52, "martin": 53, "monroe": 54,
    "nassau": 55, "okaloosa": 56, "okeechobee": 57, "orange": 58, "osceola": 59,
    "palm beach": 60, "pasco": 61, "pinellas": 62, "polk": 63, "putnam": 64,
    "st johns": 65, "st. johns": 65, "saint johns": 65, "st lucie": 66, "st. lucie": 66,
    "saint lucie": 66, "santa rosa": 67, "sarasota": 68, "seminole": 69, "sumter": 70,
    "suwannee": 71, "taylor": 72, "union": 73, "volusia": 74, "wakulla": 75, "walton": 76,
    "washington": 77}


def codigo_condado(nombre):
    """'Hillsborough Taxdeed' -> 39 ; None si no es de Florida o no se reconoce."""
    n = re.sub(r"\s*tax\s*deed\s*$", "", (nombre or "").strip(), flags=re.I).lower().strip()
    return CONDADOS.get(n)


def _variantes(pid):
    """Formas en que el numero del portal puede estar escrito en el catastro.
    Varios condados ordenan distinto seccion-municipio-rango (33-29-15 vs 15-29-33)."""
    if not pid:
        return []
    crudo = pid.strip().upper()
    out = [normalizar(pid), crudo,                     # Putnam lo guarda con guiones
           normalizar(pid) + "R"]                      # Duval le agrega una R al final
    partes = re.split(r"[-\s]", crudo)
    if len(partes) >= 4 and all(len(x) == 2 for x in partes[:3]):
        girado = [partes[2], partes[1], partes[0]] + partes[3:]
        out += [normalizar("".join(girado)), " ".join(girado)]   # Pinellas, con espacios
    return [x for i, x in enumerate(out) if x and x not in out[:i]]


def _clave(fila):
    return f'{fila.get("Condado")}|{fila.get("AID")}'


def parcela_de(fila, usar_cache=True):
    """La parcela del catastro para una propiedad de la base, o None.

    1) por numero de parcela (en muchos condados coincide con el del portal);
    2) si no, ubicando la direccion y buscando esa direccion en la manzana.
    """
    clave = _clave(fila)
    if usar_cache:
        guardado = _leer("parcelas", clave)
        if guardado is not None:
            return guardado or None
    p = None
    co = codigo_condado(fila.get("Condado"))
    if co is None:                     # sin condado no se puede asegurar la parcela
        _guardar("parcelas", clave, {})
        return None
    for pid in _variantes(fila.get("Parcel ID")):
        fs = _consultar(where=f"PARCEL_ID='{pid}' AND CO_NO={co}")
        if fs:
            p = fs[0]
            break
    direccion = (fila.get("Property Address") or "").strip().upper()
    if p is None and re.match(r"^\d", direccion):
        geo = fema.geocodificar(direccion)
        if geo:
            lon, lat = geo[0], geo[1]
            numero = direccion.split()[0]
            for d in (0.0012, 0.0025):
                fs = _consultar(geometry=f"{lon - d},{lat - d},{lon + d},{lat + d}",
                                geometryType="esriGeometryEnvelope", inSR=4326,
                                spatialRel="esriSpatialRelIntersects", where=f"CO_NO={co}")
                # el portal pega la ciudad a la calle ("1982 W 16TH ST JACKSONVILLE, FL"):
                # sirve la parcela cuya calle completa es el comienzo de esa direccion
                cand = [f for f in fs if (f.get("PHY_ADDR1") or "").strip()
                        and (f.get("PHY_ADDR1") or "").upper().startswith(numero + " ")
                        and direccion.startswith((f.get("PHY_ADDR1") or "").upper().strip())]
                if cand:
                    p = max(cand, key=lambda f: len(f.get("PHY_ADDR1") or ""))
                    break
    _guardar("parcelas", clave, p or {})
    return p


def vecinos(lon, lat, grados=0.0018, usar_cache=True):
    """Parcelas alrededor (~200 m a la redonda con el valor por defecto)."""
    clave = f"{lon:.5f},{lat:.5f},{grados}"
    if usar_cache:
        guardado = _leer("vecinos", clave)
        if guardado is not None:
            return guardado
    fs = _consultar(geometry=f"{lon - grados},{lat - grados},{lon + grados},{lat + grados}",
                    geometryType="esriGeometryEnvelope", inSR=4326,
                    spatialRel="esriSpatialRelIntersects", returnGeometry="true")
    for f in fs:
        f.pop("rings", None)              # para los vecinos alcanza con el centro
    _guardar("vecinos", clave, fs)
    return fs


# ---------------------------------------------------------------- valor
def ventas_de_mercado(fs, desde=2024):
    return [f for f in fs if (f.get("QUAL_CD1") or "").strip() == VENTA_DE_MERCADO
            and (f.get("SALE_YR1") or 0) >= desde and (f.get("SALE_PRC1") or 0) > 20_000]


def valor_comercial(p, vecinas, zhvi=None):
    """Valor comercial estimado y como se llego a el.

    Casas: tres metodos y se queda con la mediana, para que ninguno solo mande:
      - ventas de mercado de casas parecidas: precio por pie2 x superficie
      - esas mismas ventas: cuanto se vendieron por encima del valor del condado,
        aplicado al valor del condado de esta casa (corrige tamano, edad y estado)
      - valor tipico de una casa en el codigo postal (Zillow), si se pasa
    Lotes: ventas de lotes vacios cercanos; si no hay, el valor del condado.
    """
    uc = (p.get("DOR_UC") or "").strip()
    jv = p.get("JV") or 0
    sf = p.get("TOT_LVG_AR") or 0
    otras = [f for f in vecinas if f.get("PARCEL_ID") != p.get("PARCEL_ID")]
    ventas = ventas_de_mercado(otras)
    res = {"jv": jv, "metodos": {}, "comps": []}

    if uc in (VACANTE, "010") or not sf:
        lotes = [f for f in ventas if (f.get("VI_CD1") or "").strip() == "V"
                 or (f.get("DOR_UC") or "").strip() in (VACANTE, "010")]
        if len(lotes) >= 2:
            rel = st.median(f["SALE_PRC1"] / f["JV"] for f in lotes if f.get("JV"))
            res["metodos"]["ventas de lotes vecinos"] = jv * rel if jv else st.median(
                f["SALE_PRC1"] for f in lotes)
            res["comps"] = lotes
        jv_lotes = [f["JV"] for f in otras if (f.get("DOR_UC") or "").strip() == VACANTE
                    and f.get("JV")]
        # el valor del condado descuenta ~15% tambien en terrenos: se corrige igual que en casas
        if len(jv_lotes) >= 3:
            res["metodos"]["lotes vecinos (valor del condado ajustado)"] = st.median(jv_lotes) / AJUSTE_JV
        if jv:
            res["metodos"]["valor del condado ajustado"] = jv / AJUSTE_JV
    else:
        parecidas = [f for f in ventas if f.get("TOT_LVG_AR")
                     and abs(f["TOT_LVG_AR"] - sf) <= 0.35 * sf
                     and (f.get("DOR_UC") or "").strip() == uc]
        if len(parecidas) >= 3:
            psf = st.median(f["SALE_PRC1"] / f["TOT_LVG_AR"] for f in parecidas)
            res["metodos"]["precio por pie2 de ventas parecidas"] = psf * sf
            rel = st.median(f["SALE_PRC1"] / f["JV"] for f in parecidas if f.get("JV"))
            if jv:
                res["metodos"]["ventas vs valor del condado"] = jv * rel
            res["comps"] = parecidas
            # el codigo postal solo cuenta como tercera opinion, nunca solo: promedia
            # casas de todos los tamanos y una casa chica no vale el promedio de la zona
            if zhvi:
                res["metodos"]["valor tipico del codigo postal"] = zhvi
        elif len(ventas) >= 3 and jv:
            rel = st.median(f["SALE_PRC1"] / f["JV"] for f in ventas if f.get("JV"))
            res["metodos"]["ventas vs valor del condado"] = jv * rel
            res["metodos"]["valor del condado ajustado"] = jv / AJUSTE_JV
            res["comps"] = ventas
        elif jv:
            res["metodos"]["valor del condado ajustado"] = jv / AJUSTE_JV

    valores = sorted(res["metodos"].values())
    res["estimado"] = st.median(valores) if valores else None
    res["n_comps"] = len(res["comps"])
    res["confianza"] = ("alta" if res["n_comps"] >= 5 else
                        "media" if res["n_comps"] >= 3 else "baja")
    return res


def entorno(p, vecinas):
    """Que hay alrededor: cuantas casas, casas moviles y lotes vacios."""
    otras = [f for f in vecinas if f.get("PARCEL_ID") != p.get("PARCEL_ID")]
    usos = {}
    for f in otras:
        u = (f.get("DOR_UC") or "").strip()
        usos[u] = usos.get(u, 0) + 1
    casas = [f["JV"] for f in otras if (f.get("DOR_UC") or "").strip() == CASA and f.get("JV")]
    return {"total": len(otras), "casas": usos.get(CASA, 0), "moviles": usos.get(MOVIL, 0),
            "vacios": usos.get(VACANTE, 0),
            "jv_casas": st.median(casas) if casas else None}
