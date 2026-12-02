"""Propiedades marcadas como favoritas; se guardan entre sesiones."""
import json
import os

from . import config


def cargar():
    try:
        with open(config.FAVORITAS, encoding="utf-8") as f:
            return set(json.load(f))
    except Exception:
        return set()


def guardar(claves):
    tmp = config.FAVORITAS + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(sorted(claves), f, ensure_ascii=False, indent=1)
    os.replace(tmp, config.FAVORITAS)
