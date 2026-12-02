"""Parcelas de Texas (TxGIO StratMap): la contraparte de catastro.py para Texas.

Fuente publica y gratis con las parcelas de los 254 condados, armada con los datos
de cada distrito tasador (CAD). El servidor no deja hacer consultas por atributo,
solo 'identify' sobre un punto, asi que todo se busca por ubicacion.

Devuelve las parcelas con los MISMOS nombres de campo que catastro.py (PARCEL_ID,
DOR_UC, JV, LND_SQFOOT...) para que el resto del analisis no distinga el estado.

Diferencias con Florida que cambian el calculo del valor:
  - el valor del distrito tasador es valor de mercado al 100% (Tax Code 23.01):
    no lleva el ajuste /0.85 de Florida.
  - Texas no publica precios de venta (estado 'non-disclosure'): no hay ventas
    comparables, el valor sale del tasador, de los vecinos y del codigo postal.
"""
import re
import statistics as st

import requests

from . import fema
from .catastro import CASA, MOVIL, VACANTE, _guardar, _leer, normalizar

URL = ("https://feature.geographic.texas.gov/arcgis/rest/services/Parcels/"
       "stratmap_land_parcels_48_most_recent/MapServer/identify")
PIXELES = 400
# Texas queda al oeste de -93.5 y Florida al este de -87.7: sirve para saber de que
# estado es un punto sin tener que pasarlo
LON_LIMITE = -90.0

# uso del suelo del Comptroller de Texas -> codigo equivalente del catastro de Florida
USO_TX = {"A": CASA, "B": "008", "C": VACANTE, "D": VACANTE, "E": CASA, "F": "010",
          "M": MOVIL, "O": VACANTE}


def es_texas(lon):
    return lon is not None and lon < LON_LIMITE


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _limpio(v):
    return None if v in (None, "", "Null", "<Null>") else v


def _a_florida(a, rings=None):
    """Atributos de StratMap -> los mismos campos que usa catastro.py."""
    a = {k.upper(): _limpio(v) for k, v in a.items()}
    tierra, mejoras = _num(a.get("LAND_VALUE")) or 0, _num(a.get("IMP_VALUE")) or 0
    mercado = _num(a.get("MKT_VALUE")) or (tierra + mejoras) or None
    uso = (a.get("STAT_LAND_USE") or a.get("LOC_LAND_USE") or "").strip().upper()
    if uso[:1] in USO_TX:
        uc = USO_TX[uso[:1]]
    else:                           # muchos tasadores no informan el uso
        uc = VACANTE if not mejoras else CASA
    area = _num(a.get("LEGAL_AREA")) or _num(a.get("GIS_AREA"))
    unidad = (a.get("LGL_AREA_UNIT") or a.get("GIS_AREA_UNIT") or "").lower()
    if area is not None and ("ac" in unidad or (not unidad and area < 1000)):
        area *= 43_560              # acres -> pies2
    p = {"PARCEL_ID": a.get("GEO_ID") or a.get("PROP_ID"), "PROP_ID": a.get("PROP_ID"),
         "DOR_UC": uc, "USO_TX": uso, "JV": mercado, "LND_VAL": tierra or None,
         "IMP_VAL": mejoras or None, "LND_SQFOOT": area, "TOT_LVG_AR": None,
         "ACT_YR_BLT": int(_num(a.get("YEAR_BUILT")) or 0) or None,
         "OWN_NAME": a.get("OWNER_NAME"),
         "PHY_ADDR1": " ".join(x for x in (a.get("SITUS_NUM"), a.get("SITUS_STRE"),
                                           a.get("SITUS_ST_1"), a.get("SITUS_ST_2")) if x),
         "PHY_CITY": a.get("SITUS_CITY"), "PHY_ZIPCD": a.get("SITUS_ZIP"),
         "COUNTY": a.get("COUNTY"), "ASMNT_YR": a.get("TAX_YEAR"),
         "S_LEGAL": a.get("LEGAL_DESC"), "FUENTE": a.get("SOURCE"), "_estado": "TX"}
    if rings:
        pts = rings[0]
        p["lon"] = sum(x[0] for x in pts) / len(pts)
        p["lat"] = sum(x[1] for x in pts) / len(pts)
    p["rings"] = rings
    return p


def _identify(lon, lat, radio, geometria=True):
    """Parcelas a menos de 'radio' grados del punto (radio 0 = la que lo contiene)."""
    d = max(radio, 0.0005)
    tol = max(0, round(radio / (2 * d) * PIXELES))
    r = requests.get(URL, params={
        "geometry": f"{lon},{lat}", "geometryType": "esriGeometryPoint", "sr": 4326,
        "layers": "all:0", "tolerance": tol,
        "mapExtent": f"{lon - d},{lat - d},{lon + d},{lat + d}",
        "imageDisplay": f"{PIXELES},{PIXELES},96",
        "returnGeometry": "true" if geometria else "false", "f": "json"}, timeout=120).json()
    if "error" in r:
        raise RuntimeError(r["error"].get("message", "error en StratMap"))
    out = []
    for x in r.get("results", []):
        rings = (x.get("geometry") or {}).get("rings")
        p = _a_florida(x.get("attributes", {}), rings)
        if not rings:                # sin geometria: el centro es el punto consultado
            p["lon"], p["lat"] = lon, lat
        out.append(p)
    return out


def _condado(nombre):
    """'Orange Sheriffsaleauctions' -> 'ORANGE' ; 'Tyler Sheriffsaleauction' -> 'TYLER'."""
    n = re.sub(r"\s*(sheriff\s*sale\s*auctions?|real\s*foreclose)\s*$", "", nombre or "",
               flags=re.I)
    return n.strip().upper()


def direccion(fila):
    """La direccion del portal con el condado y el estado, para poder ubicarla
    (en Texas muchas vienen solo con calle y numero)."""
    d = (fila.get("Property Address") or "").strip()
    if d and not re.search(r"\bTX\b", d.upper()):
        d = f"{d}, {_condado(fila.get('Condado')).title()} County, TX"
    return d


def parcela_de(fila, usar_cache=True):
    """La parcela de una propiedad de la base: se ubica la direccion y, entre las
    parcelas de alrededor, se elige la del mismo numero de cuenta del portal."""
    clave = f'TX|{fila.get("Condado")}|{fila.get("AID")}'
    if usar_cache:
        guardado = _leer("parcelas", clave)
        if guardado is not None:
            return guardado or None
    cuenta = normalizar(fila.get("Parcel ID"))
    condado = _condado(fila.get("Condado"))
    geo = fema.geocodificar(direccion(fila))
    p = None
    if geo:
        lon, lat = geo[0], geo[1]
        for radio in (0.0008, 0.003):
            cand = [x for x in _identify(lon, lat, radio)
                    if not condado or (x.get("COUNTY") or "").upper() == condado]
            igual = [x for x in cand if cuenta and cuenta in (normalizar(x.get("PARCEL_ID")),
                                                                normalizar(x.get("PROP_ID")))]
            if igual:
                p = dict(igual[0], _coincide="cuenta")
                break
        if p is None and geo[3]:         # direccion exacta: la parcela donde cae el punto
            dentro = [x for x in _identify(lon, lat, 0)
                      if not condado or (x.get("COUNTY") or "").upper() == condado]
            # sin cuenta igual puede ser otra parcela (ej. el complejo de un depto)
            p = dict(dentro[0], _coincide="ubicacion (verificar)") if dentro else None
    # StratMap no tiene todos los condados (Smith, Travis) y algunos tasadores no le
    # pasan valores (Dallas en $0): ahi se completa con Regrid, que busca por cuenta
    if p is None or not p.get("JV"):
        p = _con_regrid(fila, p) or p
    _guardar("parcelas", clave, p or {})
    return p


def _con_regrid(fila, p):
    from . import regrid
    if not regrid.hay_token():
        return None
    r = regrid.consultar(fila)
    if r.get("_estatus") != "ok":
        return None
    total, tierra = _num(r.get("valor_total")), _num(r.get("valor_terreno"))
    mejoras = _num(r.get("valor_mejoras"))
    p = dict(p or {"PARCEL_ID": fila.get("Parcel ID"), "_estado": "TX", "rings": None,
                   "COUNTY": _condado(fila.get("Condado"))})
    p.update({"JV": total or ((tierra or 0) + (mejoras or 0)) or None,
              "LND_VAL": tierra or None, "IMP_VAL": mejoras or None,
              "LND_SQFOOT": _num(r.get("sqft_lote")) or p.get("LND_SQFOOT"),
              "ACT_YR_BLT": int(_num(r.get("anio")) or 0) or p.get("ACT_YR_BLT"),
              "DOR_UC": VACANTE if r.get("lote_vacio") else CASA,
              "USO_TX": r.get("uso") or p.get("USO_TX"),
              "PHY_ADDR1": r.get("direccion") or p.get("PHY_ADDR1"),
              "OWN_NAME": r.get("dueno") or p.get("OWN_NAME"),
              "FUENTE": "Regrid", "REGRID_URL": r.get("url"), "_coincide": "cuenta (Regrid)"})
    if not p.get("lon") and _num(r.get("lon")):
        p["lon"], p["lat"] = _num(r.get("lon")), _num(r.get("lat"))
    return p


def vecinos(lon, lat, grados=0.0018, usar_cache=True):
    clave = f"TX|{lon:.5f},{lat:.5f},{grados}"
    if usar_cache:
        guardado = _leer("vecinos", clave)
        if guardado is not None:
            return guardado
    fs = _identify(lon, lat, grados)
    for f in fs:
        f.pop("rings", None)
    _guardar("vecinos", clave, fs)
    return fs


def valor_comercial(p, vecinas, zhvi=None):
    """Misma salida que catastro.valor_comercial, con los metodos que Texas permite:
      - valor de mercado del distrito tasador (ya es 100% de mercado)
      - casas: mediana del valor de las casas vecinas (solo como referencia de zona)
      - lotes: valor por pie2 de los lotes vacios vecinos x superficie del lote
      - valor tipico del codigo postal (Zillow), si se pasa
    """
    uc = (p.get("DOR_UC") or "").strip()
    jv = p.get("JV") or 0
    otras = [f for f in vecinas if f.get("PARCEL_ID") != p.get("PARCEL_ID") and f.get("JV")]
    res = {"jv": jv, "metodos": {}, "comps": [], "fuente": "tasador (TX, sin ventas publicas)"}
    if jv:
        res["metodos"]["valor de mercado del distrito tasador"] = jv
    if uc in (VACANTE, "010"):
        lotes = [f for f in otras if f.get("DOR_UC") == VACANTE and f.get("LND_SQFOOT")]
        if len(lotes) >= 3 and p.get("LND_SQFOOT"):
            psf = st.median(f["JV"] / f["LND_SQFOOT"] for f in lotes)
            res["metodos"]["lotes vecinos (valor por pie2)"] = psf * p["LND_SQFOOT"]
            res["comps"] = lotes
    else:
        casas = [f for f in otras if f.get("DOR_UC") == uc and f.get("IMP_VAL")]
        if len(casas) >= 3:
            res["metodos"]["casas vecinas (mediana del tasador)"] = st.median(
                f["JV"] for f in casas)
            res["comps"] = casas
        if zhvi:
            res["metodos"]["valor tipico del codigo postal"] = zhvi
    valores = sorted(res["metodos"].values())
    res["estimado"] = st.median(valores) if valores else None
    res["n_comps"] = len(res["comps"])
    # sin ventas reales la confianza nunca es alta
    res["confianza"] = "media" if jv and res["n_comps"] >= 3 else "baja"
    return res
