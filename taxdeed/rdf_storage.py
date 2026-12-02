"""Almacenamiento de datos RDF del sistema TaxDeed Recommender.

Convierte la base SQLite del sistema (taxdeed.db) a un grafo RDF/Turtle
siguiendo la ontologia levantada en la Sesion 8 (docs/sesion08_modelo_rdf_owl_sparql.md).

Patron de URIs:
    http://taxdeed.equipo7.edu.co/recurso/{tipo}-{condado}-{identificador}
Espacio propio:
    td: http://taxdeed.equipo7.edu.co/onto#
"""
import json
import os
import re
import sqlite3
from datetime import datetime

from rdflib import Graph, Namespace, Literal, URIRef
from rdflib.namespace import RDF, RDFS, XSD

from . import config

TD = Namespace("http://taxdeed.equipo7.edu.co/onto#")
RES = Namespace("http://taxdeed.equipo7.edu.co/recurso/")
GEO = Namespace("http://www.w3.org/2003/01/geo/wgs84_pos#")


def _slug(texto):
    if texto is None:
        return "nn"
    s = re.sub(r"[^A-Za-z0-9]+", "_", str(texto).strip())
    return s.strip("_").lower() or "nn"


def _limpia_pid(parcel_id):
    return re.sub(r"[^A-Za-z0-9]+", "", str(parcel_id or ""))


def _zona_a_categoria(zona, subtipo):
    """Regla 9.4 de la Sesion 8: zona FEMA -> categoria de riesgo."""
    z = (zona or "").upper().strip()
    st = (subtipo or "").upper()
    if "FLOODWAY" in st or z == "OPEN WATER":
        return "Imposible construir"
    if z in {"A", "AE", "AH", "AO", "AR", "A99", "V", "VE"}:
        return "Alto"
    if z == "X" and ("0.2 PCT ANNUAL CHANCE" in st or "LEVEE" in st):
        return "Moderado"
    if z == "X":
        return "Bajo"
    return "Sin datos"


def _fecha_subasta(datos):
    """Extrae YYYY-MM-DD de los datos JSON, si aparece."""
    if not datos:
        return None
    for k in ("Fecha Subasta", "Sale Date", "Auction Date"):
        v = datos.get(k)
        if v:
            m = re.search(r"(\d{4})-(\d{2})-(\d{2})", str(v))
            if m:
                return m.group(0)
            m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", str(v))
            if m:
                mm, dd, yy = m.groups()
                return f"{yy}-{int(mm):02d}-{int(dd):02d}"
    return None


def _hora_subasta(datos):
    if not datos:
        return None
    for k in ("Hora Subasta", "Sale Time", "Auction Time"):
        v = datos.get(k)
        if v:
            m = re.search(r"(\d{1,2}):(\d{2})(?::(\d{2}))?", str(v))
            if m:
                h, mi, se = int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)
                return f"{h:02d}:{mi:02d}:{se:02d}"
    return None


# Mapeo del estatus interno al vocabulario de la ontologia (Sesion 8, 9.3)
ESTATUS_ONTO = {
    "Activa": "Activa",
    "Redimida": "Redimida",
    "Vendida": "Vendida",
    "Cancelada": "Cancelada",
    "Ya no aparece": "Ya no aparece",
    "Subasta pasada": "Subasta pasada",
}


def construir_grafo(db_path=None, limite=None, fema_db=None):
    """Lee la BD y devuelve un rdflib.Graph con la ontologia poblada.

    db_path:  ruta a taxdeed.db. Por defecto config.DB.
    limite:   si se indica, solo procesa N lotes (util para pruebas rapidas).
    fema_db:  ruta a fema_cache.sqlite (si existe, enriquece con FEMA).
    """
    db_path = db_path or config.DB
    g = Graph()
    g.bind("td", TD)
    g.bind("res", RES)
    g.bind("geo", GEO)
    g.bind("xsd", XSD)
    g.bind("rdfs", RDFS)

    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row

    # ------ FEMA cache + coords (opcional) ------
    # La cache usa clave compuesta: "ESTADO|Condado|parcel_id|direccion".
    # Se indexa por (condado_normalizado, parcel_id_limpio) para cruzar con propiedades.
    fema_idx = {}
    coords_idx = {}
    if fema_db and os.path.exists(fema_db):
        try:
            fcon = sqlite3.connect(fema_db)
            tablas = {r[0] for r in fcon.execute(
                "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if "zonas" in tablas:
                for clave, datos_json, _ in fcon.execute("SELECT clave, datos, cuando FROM zonas"):
                    parts = clave.split("|")
                    if len(parts) < 3:
                        continue
                    cond = _slug(parts[1].replace(" Tax Deed", "").replace(" Taxdeed", ""))
                    pid = _limpia_pid(parts[2])
                    if not cond or not pid:
                        continue
                    try:
                        fema_idx[(cond, pid)] = json.loads(datos_json)
                    except Exception:
                        pass
            if "coords" in tablas:
                for clave, lon, lat, exacta, _ in fcon.execute(
                        "SELECT clave, lon, lat, exacta, cuando FROM coords"):
                    parts = clave.split("|")
                    if len(parts) < 3:
                        continue
                    cond = _slug(parts[1].replace(" Tax Deed", "").replace(" Taxdeed", ""))
                    pid = _limpia_pid(parts[2])
                    if cond and pid and lat and lon:
                        coords_idx[(cond, pid)] = (lat, lon, bool(exacta))
            fcon.close()
        except Exception:
            pass

    # ------ Condados ------
    condados_vistos = set()
    sql = ("SELECT condado, estado, aid, fecha_subasta, case_number, parcel_id, "
           "opening_bid, assessed, estatus, estatus_detalle, dominio, datos "
           "FROM propiedades")
    if limite:
        sql += f" LIMIT {int(limite)}"

    jornadas_vistas = set()  # (condado, fecha) -> ya emitida
    casos_vistos = set()
    certs_vistos = set()
    contados = {"condados": 0, "jornadas": 0, "lotes": 0, "propiedades": 0,
                "casos": 0, "certificados": 0, "valoraciones": 0,
                "fema": 0, "riesgos": 0, "ubicaciones": 0, "recomendaciones": 0}

    for fila in con.execute(sql):
        r = dict(fila)
        condado_nombre = (r["condado"] or "").replace(" Taxdeed", "").strip()
        condado_slug = _slug(condado_nombre)
        aid = r["aid"]
        estado_us = r["estado"] or "FL"
        if not condado_slug or not aid:
            continue
        datos = {}
        if r.get("datos"):
            try:
                datos = json.loads(r["datos"])
            except Exception:
                datos = {}

        # ------ Condado ------
        if condado_slug not in condados_vistos:
            uri_c = URIRef(f"{RES}condado-{condado_slug}")
            g.add((uri_c, RDF.type, TD.Condado))
            g.add((uri_c, RDFS.label, Literal(condado_nombre)))
            if r.get("dominio"):
                g.add((uri_c, TD.portalSubastas, Literal(r["dominio"], datatype=XSD.anyURI)))
            g.add((uri_c, TD.estado, Literal(estado_us)))
            condados_vistos.add(condado_slug)
            contados["condados"] += 1

        # ------ Subasta (jornada) ------
        fecha = r.get("fecha_subasta") or _fecha_subasta(datos)
        hora = _hora_subasta(datos)
        if fecha:
            key_j = (condado_slug, fecha)
            uri_j = URIRef(f"{RES}subasta-{condado_slug}-{fecha.replace('-', '')}")
            if key_j not in jornadas_vistas:
                g.add((uri_j, RDF.type, TD.Subasta))
                g.add((uri_j, TD.perteneceACondado, URIRef(f"{RES}condado-{condado_slug}")))
                g.add((uri_j, TD.fechaSubasta, Literal(fecha, datatype=XSD.date)))
                if hora:
                    g.add((uri_j, TD.horaSubasta, Literal(hora, datatype=XSD.time)))
                g.add((uri_j, TD.fuenteOrigen, Literal("RealTaxDeed")))
                jornadas_vistas.add(key_j)
                contados["jornadas"] += 1
        else:
            uri_j = None

        # ------ LoteDeSubasta ------
        uri_lote = URIRef(f"{RES}lote-{condado_slug}-{aid}")
        g.add((uri_lote, RDF.type, TD.LoteDeSubasta))
        g.add((uri_lote, TD.identificadorPortal, Literal(str(aid))))
        if uri_j is not None:
            g.add((uri_lote, TD.ofertadoEn, uri_j))
        if r.get("opening_bid") is not None:
            g.add((uri_lote, TD.pujaInicial,
                   Literal(f"{r['opening_bid']:.2f}", datatype=XSD.decimal)))
        tipo_caso = datos.get("Case Type")
        if tipo_caso:
            g.add((uri_lote, TD.tipoCaso, Literal(tipo_caso)))
        url_ficha = datos.get("URL")
        if url_ficha:
            g.add((uri_lote, TD.urlFicha, Literal(url_ficha, datatype=XSD.anyURI)))
        est_onto = ESTATUS_ONTO.get(r.get("estatus") or "", r.get("estatus") or "Activa")
        g.add((uri_lote, TD.estadoSeguimiento, Literal(est_onto)))
        if r.get("estatus_detalle"):
            g.add((uri_lote, TD.detalleEstado, Literal(r["estatus_detalle"])))
        g.add((uri_lote, TD.fuenteOrigen, Literal("RealTaxDeed")))
        if r.get("primera_vez"):
            g.add((uri_lote, TD.fechaCaptura,
                   Literal(r["primera_vez"][:10], datatype=XSD.date)))
        contados["lotes"] += 1

        # ------ Caso / Certificado ------
        case_num = r.get("case_number") or datos.get("Case Number")
        if case_num:
            caso_slug = _slug(case_num)
            uri_caso = URIRef(f"{RES}caso-{caso_slug}")
            if caso_slug not in casos_vistos:
                g.add((uri_caso, RDF.type, TD.Caso))
                g.add((uri_caso, RDFS.label, Literal(case_num)))
                casos_vistos.add(caso_slug)
                contados["casos"] += 1
            g.add((uri_lote, TD.identificadaPorCaso, uri_caso))

        cert_num = datos.get("Certificate Number")
        if cert_num:
            cert_slug = _slug(cert_num)
            uri_cert = URIRef(f"{RES}certificado-{cert_slug}")
            if cert_slug not in certs_vistos:
                g.add((uri_cert, RDF.type, TD.Certificado))
                g.add((uri_cert, RDFS.label, Literal(cert_num)))
                certs_vistos.add(cert_slug)
                contados["certificados"] += 1
            g.add((uri_lote, TD.identificadaPorCertificado, uri_cert))

        # ------ Propiedad ------
        parcel_id = r.get("parcel_id") or datos.get("Parcel ID")
        if not parcel_id:
            continue
        pid_clean = _limpia_pid(parcel_id)
        uri_prop = URIRef(f"{RES}propiedad-{condado_slug}-{pid_clean}")
        g.add((uri_prop, RDF.type, TD.Propiedad))
        g.add((uri_prop, TD.tieneParcelID, Literal(str(parcel_id))))
        direccion = datos.get("Property Address")
        if direccion:
            g.add((uri_prop, TD.direccion, Literal(direccion)))
        legal = datos.get("Legal Description")
        if legal:
            g.add((uri_prop, TD.descripcionLegal, Literal(legal[:500])))
        g.add((uri_prop, TD.seSubastaEn, uri_lote))
        g.add((uri_prop, TD.estadoEnlace, Literal("sin_acceso" if estado_us == "FL" else "no_resuelto")))
        g.add((uri_prop, TD.fuenteOrigen, Literal("RealTaxDeed")))
        contados["propiedades"] += 1

        # ------ Valoracion economica ------
        if r.get("assessed") is not None:
            uri_val = URIRef(f"{RES}valoracion-{condado_slug}-{pid_clean}")
            g.add((uri_val, RDF.type, TD.ValoracionEconomica))
            g.add((uri_val, TD.valorCatastralTotal,
                   Literal(f"{r['assessed']:.2f}", datatype=XSD.decimal)))
            g.add((uri_val, TD.fuenteOrigen, Literal("RealTaxDeed")))
            g.add((uri_prop, TD.tieneValoracion, uri_val))
            contados["valoraciones"] += 1

        # ------ Ubicacion (geo:lat/geo:long) ------
        coord = coords_idx.get((condado_slug, pid_clean))
        if coord:
            lat, lon, exacta = coord
            uri_ubi = URIRef(f"{RES}ubicacion-{condado_slug}-{pid_clean}")
            g.add((uri_ubi, RDF.type, TD.Ubicacion))
            g.add((uri_ubi, GEO.lat, Literal(f"{lat:.10f}", datatype=XSD.decimal)))
            g.add((uri_ubi, GEO.long, Literal(f"{lon:.10f}", datatype=XSD.decimal)))
            g.add((uri_ubi, TD.precisionUbicacion, Literal("exacta" if exacta else "aproximada")))
            g.add((uri_ubi, TD.fuenteOrigen, Literal("US Census Geocoder" if exacta else "Esri World Geocoder")))
            g.add((uri_prop, TD.tieneUbicacion, uri_ubi))
            contados["ubicaciones"] += 1

        # ------ FEMA (si hay cache) ------
        fema = fema_idx.get((condado_slug, pid_clean))
        if fema and fema.get("_estatus") == "ok":
            uri_fema = URIRef(f"{RES}fema-{condado_slug}-{pid_clean}")
            g.add((uri_fema, RDF.type, TD.FEMA))
            zona = fema.get("zona") or fema.get("fld_zone") or fema.get("FLD_ZONE")
            subtipo = fema.get("subtipo") or fema.get("zone_subty") or fema.get("ZONE_SUBTY")
            sfha = fema.get("sfha") or fema.get("sfha_tf") or fema.get("SFHA_TF")
            bfe = fema.get("bfe") or fema.get("static_bfe") or fema.get("STATIC_BFE")
            if zona:
                g.add((uri_fema, TD.zonaInundacionFEMA, Literal(zona)))
            if subtipo:
                g.add((uri_fema, TD.subtipoZona, Literal(subtipo)))
            if sfha is not None:
                g.add((uri_fema, TD.esZonaEspecial,
                       Literal(str(sfha).upper() == "T", datatype=XSD.boolean)))
            if bfe not in (None, "", "-9999"):
                try:
                    g.add((uri_fema, TD.elevacionBaseInundacion,
                           Literal(f"{float(bfe):.2f}", datatype=XSD.decimal)))
                except Exception:
                    pass
            g.add((uri_fema, TD.fuenteOrigen, Literal("FEMA NFHL")))
            g.add((uri_prop, TD.tieneDatosFEMA, uri_fema))
            contados["fema"] += 1

            # Factor de riesgo derivado
            cat = _zona_a_categoria(zona, subtipo)
            uri_riesgo = URIRef(f"{RES}riesgo-inund-{condado_slug}-{pid_clean}")
            g.add((uri_riesgo, RDF.type, TD.RiesgoInundacion))
            g.add((uri_riesgo, TD.derivadoDe, uri_fema))
            g.add((uri_riesgo, TD.categoriaRiesgo, Literal(cat)))
            g.add((uri_riesgo, TD.fuenteOrigen, Literal("Inferencia")))
            g.add((uri_prop, TD.presentaRiesgo, uri_riesgo))
            contados["riesgos"] += 1

            # Recomendacion (regla 9.4)
            if r.get("opening_bid") is not None and r.get("assessed"):
                puja = r["opening_bid"]
                cat_val = r["assessed"]
                descuento_pct = ((cat_val - puja) / cat_val) * 100 if cat_val else 0
                if cat == "Imposible construir":
                    clase_rec, pobl = TD.RecomendacionDesaconsejada, True
                elif cat == "Bajo":
                    clase_rec, pobl = TD.RecomendacionFavorable, True
                elif cat in ("Alto", "Moderado"):
                    if descuento_pct >= 30:
                        clase_rec, pobl = TD.RecomendacionFavorable, True
                    else:
                        clase_rec, pobl = TD.RecomendacionDesaconsejada, True
                else:
                    clase_rec, pobl = None, False
                if pobl:
                    uri_rec = URIRef(f"{RES}recomendacion-{condado_slug}-{pid_clean}")
                    g.add((uri_rec, RDF.type, clase_rec))
                    g.add((uri_rec, TD.aplicaA, uri_prop))
                    g.add((uri_rec, TD.margenDescuento,
                           Literal(f"{descuento_pct:.2f}", datatype=XSD.decimal)))
                    g.add((uri_rec, TD.fuenteOrigen, Literal("Inferencia")))
                    contados["recomendaciones"] += 1

    con.close()
    return g, contados


def exportar_turtle(ruta_salida, db_path=None, limite=None, fema_db=None):
    """Genera el archivo .ttl con el grafo poblado."""
    g, contados = construir_grafo(db_path=db_path, limite=limite, fema_db=fema_db)
    g.serialize(destination=ruta_salida, format="turtle")
    return ruta_salida, contados, len(g)


def ejecutar_sparql(ruta_turtle, consulta):
    """Carga el .ttl y ejecuta una consulta SPARQL. Devuelve filas."""
    g = Graph()
    g.parse(ruta_turtle, format="turtle")
    return list(g.query(consulta))


if __name__ == "__main__":
    import sys
    out = sys.argv[1] if len(sys.argv) > 1 else "taxdeed.ttl"
    lim = int(sys.argv[2]) if len(sys.argv) > 2 else None
    fema = os.path.join(config.BASE_DIR, "fema_cache.sqlite")
    ruta, c, n = exportar_turtle(out, limite=lim, fema_db=fema if os.path.exists(fema) else None)
    print(f"[OK] Grafo RDF generado: {ruta}")
    print(f"     Triples totales: {n:,}")
    for k, v in c.items():
        print(f"     {k:15s}: {v:,}")
