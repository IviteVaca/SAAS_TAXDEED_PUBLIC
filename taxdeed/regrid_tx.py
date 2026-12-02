"""Texas: ficha COMPLETA de Regrid para cada propiedad de la base, verificada.

Por cada propiedad se baja todo lo que la API entrega (campos estandar y premium,
campos propios del condado, edificios, zonificacion, direcciones y dueno ampliado)
y se guarda entero en regrid_tx.sqlite, aparte de la base principal.

Como se busca:
  - direccion valida (numero + calle: '2023 PINE ST, ORANGE, TX 77632') -> por direccion
  - si no ('WERCHAN', 'VACANT LOT IN 3800 BLK OF 19TH', vacia)            -> por cuenta
y SIEMPRE se verifica que la parcela devuelta sea la del portal (cuenta y direccion).

    python -m taxdeed.regrid_tx            # todas las de Texas que falten
    python -m taxdeed.regrid_tx --forzar   # todas de nuevo
"""
import json
import re
import sqlite3
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

from . import db, regrid
from .catastro import normalizar
from .texas import _condado

from . import config as _cfg
ARCHIVO = _cfg.ruta("regrid_tx.sqlite")
_lock = threading.Lock()

# lo que no es una direccion aunque empiece con numero
NO_DIRECCION = re.compile(r"\b(BLK|BLOCK|VACANT|LOTS?\s+(IN|ON|OF)|ACCOUNTS?|TRACT|ABST|"
                          r"ACRES?|UNKNOWN|N/A|NONE|NOT\s+ASSIGNED)\b")


# ---------------------------------------------------------------- direccion
def limpiar_direccion(d):
    """'7802CRAZY HORSE' -> '7802 CRAZY HORSE' ;
    'VACANT LOT AT 1105 10TH AVE N, TEXAS CITY' -> '1105 10TH AVE N, TEXAS CITY'."""
    d = re.sub(r"\s+", " ", (d or "").upper()).strip(" ,")
    d = re.sub(r"^VACANT (LOT|LAND|TRACT) AT (?=\d)", "", d)
    return re.sub(r"^(\d+)([A-Z]{3,})", r"\1 \2", d)


def direccion_valida(d):
    """Numero de casa + nombre de calle. '2023 PINE ST, ORANGE, TX 77632' o
    '1 E LUTCHER AVE' si; 'PINE ST, ORANGE, TX 77632', '00000 LAS RUSIAS' o
    'VACANT LOT IN 3800 BLK OF 19TH' no."""
    d = limpiar_direccion(d)
    calle = d.split(",")[0]
    m = re.match(r"^(\d+)[A-Z]?(-\d+)?\s+(.+)$", calle)
    return bool(m and int(m.group(1)) > 0 and re.search(r"[A-Z]", m.group(3))
                and not NO_DIRECCION.search(d))


def _numero_y_calle(d):
    m = re.match(r"^(\d+)[A-Z]?\s+(?:[NSEW]\s+|NORTH\s+|SOUTH\s+|EAST\s+|WEST\s+)?([A-Z0-9]+)",
                 limpiar_direccion(d).split(",")[0])
    return (m.group(1), m.group(2)) if m else (None, None)


# ---------------------------------------------------------------- verificacion
def _sin_ceros(x):
    return normalizar(x).lstrip("0")


def _ids(fields):
    return {_sin_ceros(fields.get(k)) for k in ("parcelnumb", "parcelnumb_no_formatting",
                                                 "alt_parcelnumb1", "alt_parcelnumb2",
                                                 "alt_parcelnumb3", "account_number",
                                                 "tax_id") if fields.get(k)}


def coincide_cuenta(cuenta, fields):
    c = _sin_ceros(cuenta)
    if not c:
        return False
    for x in _ids(fields):
        if c == x or (min(len(c), len(x)) >= 8 and (c in x or x in c)):
            return True
    return False


def coincide_direccion(direccion, fields):
    num, calle = _numero_y_calle(direccion)
    if not num:
        return False
    n2, c2 = _numero_y_calle(fields.get("address") or "")
    return num == n2 and calle == c2


def verificar(fila, fields):
    cuenta = coincide_cuenta(fila.get("Parcel ID"), fields)
    direc = coincide_direccion(fila.get("Property Address"), fields)
    if cuenta and direc:
        return "verificada: cuenta y direccion"
    if cuenta:
        return "verificada: cuenta"
    if direc:
        return "dudosa: misma direccion, otra cuenta"
    return "no coincide"


# ---------------------------------------------------------------- guardado
def _con():
    con = sqlite3.connect(ARCHIVO, timeout=30)
    con.execute("""CREATE TABLE IF NOT EXISTS fichas (
        clave TEXT PRIMARY KEY, condado TEXT, aid TEXT, cuenta TEXT, direccion_portal TEXT,
        direccion_valida INTEGER, metodo TEXT, estatus TEXT, verificacion TEXT,
        parcelnumb TEXT, ll_uuid TEXT, fields TEXT, extras TEXT, geometria TEXT,
        cuando TEXT)""")
    return con


def _guardar(fila, **d):
    with _lock, _con() as con:
        con.execute("""INSERT OR REPLACE INTO fichas VALUES
            (?,?,?,?,?,?,?,?,?,?,?,?,?,?,datetime('now'))""", (
            f'{fila["Condado"]}|{fila["AID"]}', fila["Condado"], str(fila["AID"]),
            fila.get("Parcel ID"), fila.get("Property Address"),
            int(direccion_valida(fila.get("Property Address"))), d.get("metodo"),
            d.get("estatus"), d.get("verificacion"), d.get("parcelnumb"), d.get("ll_uuid"),
            json.dumps(d.get("fields") or {}, ensure_ascii=False),
            json.dumps(d.get("extras") or {}, ensure_ascii=False),
            json.dumps(d.get("geometria"), ensure_ascii=False)))


def ya_bajadas():
    with _lock, _con() as con:
        return {r[0] for r in con.execute("SELECT clave FROM fichas WHERE estatus='ok'")}


# ---------------------------------------------------------------- API
# todo lo que la cuenta permita: campos del condado, edificios, direcciones,
# dueno ampliado y zonificacion
COMPLETO = {"return_custom": "true", "return_geometry": "true",
            "return_matched_buildings": "true", "return_matched_addresses": "true",
            "return_enhanced_ownership": "true", "return_zoning": "true"}


def _buscar(endpoint, params, tok):
    codigo, js = regrid._pedir(endpoint, dict(COMPLETO, **params), tok, timeout=60)
    return codigo, js, (js.get("parcels") or {}).get("features") or []


def _elegir(fila, feats):
    """Entre lo que devuelve Regrid, la parcela que mejor se verifica."""
    orden = ["verificada: cuenta y direccion", "verificada: cuenta",
             "dudosa: misma direccion, otra cuenta", "no coincide"]
    mejor = min(feats, key=lambda f: orden.index(verificar(fila, f["properties"]["fields"])))
    return mejor, verificar(fila, mejor["properties"]["fields"])


def _extras(js, feat):
    uuid = feat["properties"].get("ll_uuid") or feat["properties"]["fields"].get("ll_uuid")

    def de(coleccion, campo_uuid):
        fs = (js.get(coleccion) or {}).get("features") or []
        return [f for f in fs if not uuid or uuid in (f.get("properties", {}).get(campo_uuid)
                                                      or [uuid])]
    return {"buildings": de("buildings", "ll_uuids"), "zoning": de("zoning", "ll_uuid"),
            "addresses": feat["properties"].get("addresses") or [],
            "enhanced_ownership": feat["properties"].get("enhanced_ownership")
            or js.get("enhanced_ownership") or [],
            "context": feat["properties"].get("context"),
            "headline": feat["properties"].get("headline"),
            "path": feat["properties"].get("path")}


def consultar(fila, tok):
    path = regrid.path_condado("TX", _condado(fila.get("Condado")).title())
    direccion = limpiar_direccion(fila.get("Property Address"))
    intentos = []
    if direccion_valida(direccion):
        intentos.append(("direccion", "/parcels/address", {"query": direccion, "path": path,
                                                           "limit": 5}))
    if fila.get("Parcel ID"):
        intentos.append(("cuenta", "/parcels/apn", {"parcelnumb": fila["Parcel ID"],
                                                    "path": path, "limit": 5}))
    if not intentos:
        _guardar(fila, metodo="-", estatus="sin direccion ni cuenta")
        return "sin direccion ni cuenta"
    candidata = None
    for metodo, endpoint, params in intentos:
        try:
            codigo, js, feats = _buscar(endpoint, params, tok)
        except Exception as e:
            return f"error de red: {e}"                # no se guarda: se reintenta
        if codigo == 403:
            _guardar(fila, metodo=metodo, estatus="sin acceso (plan)")
            return "sin acceso (plan)"
        if codigo == 401:
            raise RuntimeError("El token de Regrid es invalido o esta vencido")
        if codigo != 200 or not feats:
            continue
        feat, verif = _elegir(fila, feats)
        if candidata is None or verif.startswith("verificada"):
            candidata = (metodo, js, feat, verif)
        # por direccion pero con otra cuenta: se confirma buscando por la cuenta
        if verif.startswith("verificada"):
            break
    if candidata is None:
        _guardar(fila, metodo=intentos[-1][0], estatus="no encontrada")
        return "no encontrada"
    metodo, js, feat, verif = candidata
    f = feat["properties"]["fields"]
    _guardar(fila, metodo=metodo, estatus="ok", verificacion=verif,
             parcelnumb=f.get("parcelnumb"), ll_uuid=f.get("ll_uuid"), fields=f,
             extras=_extras(js, feat), geometria=feat.get("geometry"))
    return f"ok ({metodo}, {verif})"


# ---------------------------------------------------------------- para la app
def _alertas(d, bid):
    """Lo que hay que mirar antes de pujar, sacado de los datos de Regrid."""
    a = []
    valor, antes = d.get("valor_total_num"), d.get("valor_anterior")
    if bid and valor and bid > valor:
        a.append(f"la puja minima (${bid:,.0f}) supera el valor (${valor:,.0f})")
    if valor and antes and valor < 0.6 * antes:
        a.append(f"el valor cayo de ${antes:,.0f} a ${valor:,.0f} (incendio, demolicion?)")
    if d.get("lote_vacio_tasador") and d.get("edificios"):
        a.append(f"figura como lote vacio pero hay {d['edificios']} construccion(es) en la imagen")
    if d.get("vive_dueno"):
        a.append("el dueno vive ahi: si es homestead tiene 2 anios para redimir (+25%/50%)")
    if d.get("sucesion"):
        a.append("dueno fallecido (sucesion): revisar herederos y titulo")
    if d.get("vacante_usps"):
        a.append("USPS la marca vacante")
    if "high" in (d.get("riesgo_fema") or "").lower():
        a.append(f"riesgo climatico FEMA: {d['riesgo_fema']}")
    if (d.get("verificacion") or "").startswith(("dudosa", "no coincide")):
        a.append(f"Regrid devolvio otra parcela ({d['verificacion']})")
    return a


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def datos_app(fila_db, f, extras, bid=None):
    """Una ficha guardada -> el dict que la app guarda en fila['_regrid']."""
    d = regrid._extraer({"fields": f, "path": extras.get("path")})
    dueno = (f.get("owner") or "").upper()
    usedesc = (f.get("usedesc") or "").upper()
    d.update({
        "_estatus": "ok", "_campos": f, "_extras": extras,
        "verificacion": fila_db["verificacion"], "metodo": fila_db["metodo"],
        "valor_total_num": _num(f.get("parval")), "valor_anterior": _num(f.get("prev_mkt_val")),
        "sqft_vivienda": f.get("tot_living_area_sf") or f.get("area_building") or "",
        "zonificacion": f.get("zoning_description") or f.get("zoning") or "",
        "vive_dueno": (f.get("owner_occupied") or "").lower() == "yes",
        "sucesion": bool(re.search(r"\bEST(ATE)?\b( OF)?", dueno)),
        "vacante_usps": (f.get("usps_vacancy") or "").upper() == "Y",
        "qoz": (f.get("qoz") or "").lower() == "yes",
        "riesgo_fema": f.get("fema_nri_risk_rating") or "",
        "edificios": len(extras.get("buildings") or []),
        "lote_vacio_tasador": "VACANT" in usedesc,
        "ingreso_zona": f.get("median_household_income"),
    })
    if d["lote_vacio_tasador"]:
        d["lote_vacio"] = True
    d["alertas"] = _alertas(d, bid)
    return d


def pegar(filas):
    """Pone en fila['_regrid'] lo ya bajado (lectura local, sin gastar consultas).
    Las que no se pudieron bajar quedan con su estatus (p.ej. 'sin acceso (plan)')."""
    tx = [r for r in filas if (r.get("Estado") or "").upper() == "TX"]
    if not tx:
        return 0
    with _lock, _con() as con:
        con.row_factory = sqlite3.Row
        guardadas = {(x["condado"], x["aid"]): x for x in con.execute("SELECT * FROM fichas")}
    n = 0
    for r in tx:
        x = guardadas.get((r.get("Condado"), str(r.get("AID"))))
        if not x:
            continue
        if x["estatus"] != "ok":
            r["_regrid"] = {"_estatus": x["estatus"]}
            continue
        bid = r.get("_bid")
        if bid is None:
            try:
                bid = float(re.sub(r"[^\d.]", "", str(r.get("Opening Bid") or "")) or 0) or None
            except ValueError:
                bid = None
        r["_regrid"] = datos_app(x, json.loads(x["fields"]), json.loads(x["extras"] or "{}"), bid)
        n += 1
    return n


def bajar(filas, progreso=None, control=None, workers=4):
    """Baja de Regrid las de Texas que falten (o que fallaron antes). Para la app."""
    tok = regrid.token()
    if not tok:
        raise RuntimeError("Falta el token de Regrid (regrid_token.txt)")
    hechas = ya_bajadas()
    pend = [r for r in filas if (r.get("Estado") or "").upper() == "TX"
            and f'{r["Condado"]}|{r["AID"]}' not in hechas]
    total, cuenta, resumen = len(pend), [0], {}

    def una(r):
        if control and control.detenido:
            return "detenido"
        res = consultar(r, tok)
        with _lock:
            cuenta[0] += 1
            k = res.split(" (")[0] if res.startswith("ok") else res
            resumen[k] = resumen.get(k, 0) + 1
        if progreso:
            progreso(cuenta[0], total)
        return res

    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(una, pend))
    pegar(filas)
    return total, resumen


def bajar_todo(forzar=False, workers=4):
    tok = regrid.token()
    if not tok:
        raise SystemExit("falta regrid_token.txt")
    db.iniciar()
    filas = [r for r in db.cargar() if (r.get("Estado") or "").upper() == "TX"]
    hechas = set() if forzar else ya_bajadas()
    pendientes = [r for r in filas if f'{r["Condado"]}|{r["AID"]}' not in hechas]
    print(f"Texas: {len(filas)} en la base, {len(pendientes)} por bajar", flush=True)
    resumen = {}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for fila, res in zip(pendientes, ex.map(lambda r: consultar(r, tok), pendientes)):
            k = res.split(" (")[0] if res.startswith("ok") else res
            resumen[k] = resumen.get(k, 0) + 1
    print("resultado:", resumen, flush=True)
    return resumen


if __name__ == "__main__":
    bajar_todo(forzar="--forzar" in sys.argv)
