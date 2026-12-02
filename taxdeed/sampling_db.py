"""Base de datos para el modulo de Sampling (due diligence previo a subasta).

Cada registro corresponde a una propiedad evaluada manualmente.
Las imagenes se guardan en tabla aparte (BLOB PNG), sin limite de cantidad.
"""
import sqlite3
import threading
from datetime import datetime

from . import config

_lock = threading.RLock()
DB_FILE = config.DB

_CAMPOS = (
    "parcel_id", "condado", "estado", "direccion", "datos_auto",
    "tipo_propiedad", "valor_zona", "gravamenes", "ocupacion",
    "zonificacion", "ano_construccion", "tamano_lote", "tamano_estructura",
    "hoa", "estado_titulo", "problemas_ambientales", "condicion",
    "ventas_comparables", "notas", "decision", "oferta_maxima", "calificacion",
)


def _con():
    con = sqlite3.connect(DB_FILE, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    return con


def iniciar():
    with _lock, _con() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS sampling (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            parcel_id       TEXT,
            condado         TEXT,
            estado          TEXT,
            direccion       TEXT,
            datos_auto      TEXT,
            tipo_propiedad  TEXT,
            valor_zona      REAL,
            gravamenes      TEXT,
            ocupacion       TEXT,
            zonificacion    TEXT,
            ano_construccion TEXT,
            tamano_lote     TEXT,
            tamano_estructura TEXT,
            hoa             TEXT,
            estado_titulo   TEXT,
            problemas_ambientales TEXT,
            condicion       TEXT,
            ventas_comparables TEXT,
            notas           TEXT,
            decision        TEXT,
            oferta_maxima   REAL,
            calificacion    TEXT,
            creado          TEXT,
            modificado      TEXT
        );
        CREATE INDEX IF NOT EXISTS ix_sampling_parcel ON sampling(parcel_id);
        CREATE TABLE IF NOT EXISTS sampling_imagenes (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            sampling_id INTEGER NOT NULL REFERENCES sampling(id) ON DELETE CASCADE,
            imagen      BLOB NOT NULL,
            orden       INTEGER DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS ix_simg_sid ON sampling_imagenes(sampling_id);
        """)
        cols = {r[1] for r in con.execute("PRAGMA table_info(sampling)").fetchall()}
        if "imagen1" in cols:
            ya_migrado = con.execute(
                "SELECT COUNT(*) FROM sampling_imagenes").fetchone()[0]
            if ya_migrado == 0:
                filas = con.execute(
                    "SELECT id, imagen1, imagen2, imagen3 FROM sampling "
                    "WHERE imagen1 IS NOT NULL OR imagen2 IS NOT NULL OR imagen3 IS NOT NULL"
                ).fetchall()
                for f in filas:
                    for i, key in enumerate(("imagen1", "imagen2", "imagen3")):
                        blob = f[key]
                        if blob:
                            con.execute(
                                "INSERT INTO sampling_imagenes (sampling_id, imagen, orden) VALUES (?,?,?)",
                                (f["id"], blob, i))
        if "calificacion" not in cols:
            try:
                con.execute("ALTER TABLE sampling ADD COLUMN calificacion TEXT")
            except Exception:
                pass


def _ahora():
    return datetime.now().isoformat(timespec="seconds")


def guardar(registro, imagenes=None):
    """Inserta o actualiza. imagenes: lista de bytes o None (no tocar). Devuelve id."""
    ahora = _ahora()
    iniciar()
    with _lock, _con() as con:
        if registro.get("id"):
            sets = ", ".join(f"{c}=?" for c in _CAMPOS)
            vals = [registro.get(c) for c in _CAMPOS] + [ahora, registro["id"]]
            con.execute(f"UPDATE sampling SET {sets}, modificado=? WHERE id=?", vals)
            rid = registro["id"]
        else:
            ph = ", ".join("?" for _ in _CAMPOS)
            cn = ", ".join(_CAMPOS)
            vals = [registro.get(c) for c in _CAMPOS] + [ahora, ahora]
            cur = con.execute(
                f"INSERT INTO sampling ({cn}, creado, modificado) VALUES ({ph}, ?, ?)", vals)
            rid = cur.lastrowid

        if imagenes is not None:
            con.execute("DELETE FROM sampling_imagenes WHERE sampling_id=?", (rid,))
            for i, blob in enumerate(imagenes):
                if blob:
                    con.execute(
                        "INSERT INTO sampling_imagenes (sampling_id, imagen, orden) VALUES (?,?,?)",
                        (rid, blob, i))
    return rid


def listar():
    iniciar()
    with _lock, _con() as con:
        filas = con.execute("""SELECT id, parcel_id, condado, estado, direccion,
            tipo_propiedad, valor_zona, decision, ocupacion, oferta_maxima,
            calificacion, creado, modificado
            FROM sampling ORDER BY modificado DESC""").fetchall()
    return [dict(f) for f in filas]


def cargar(id_):
    iniciar()
    with _lock, _con() as con:
        fila = con.execute("SELECT * FROM sampling WHERE id=?", (id_,)).fetchone()
        if not fila:
            return None
        reg = dict(fila)
        imgs = con.execute(
            "SELECT imagen FROM sampling_imagenes WHERE sampling_id=? ORDER BY orden",
            (id_,)).fetchall()
        reg["_imagenes"] = [r["imagen"] for r in imgs]
    return reg


def eliminar(id_):
    iniciar()
    with _lock, _con() as con:
        con.execute("DELETE FROM sampling_imagenes WHERE sampling_id=?", (id_,))
        con.execute("DELETE FROM sampling WHERE id=?", (id_,))


def buscar_por_parcel(parcel_id):
    try:
        con = sqlite3.connect(config.DB, timeout=10)
        con.row_factory = sqlite3.Row
        fila = con.execute(
            "SELECT * FROM propiedades WHERE parcel_id=? LIMIT 1", (parcel_id,)
        ).fetchone()
        con.close()
        if fila:
            return dict(fila)
    except Exception:
        pass
    return None
