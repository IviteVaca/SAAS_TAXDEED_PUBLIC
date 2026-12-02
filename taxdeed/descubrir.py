"""Descubridor de condados.

Lee el menu "Jump To" EN VIVO desde Miami-Dade y resuelve el dominio real de
cada condado, guardando el resultado en mapa_condados.csv.

Usa el CSV como cache: solo resuelve los condados NUEVOS (los que todavia no
estan en el archivo), asi que si manana agregan un condado al sistema, aparece
solo sin tocar codigo.

    python -m taxdeed.descubrir
"""
import csv
import os
import time

from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

from . import config
from .utils import log
from .worker import Worker

BASE_MENU = "https://www.miamidade.realforeclose.com"
MENU_URL = f"{BASE_MENU}/index.cfm?ZACTION=USER&ZMETHOD=CALENDAR"
COLUMNAS = ["Estado", "id", "Condado", "Dominio"]


def leer_opciones(w, estado_fijo=None):
    """(Estado, id, Condado) de cada opcion del menu Jump To.
    Florida agrupa por estado (optgroup); Texas lista las opciones sueltas."""
    res = []
    grupos = w.driver.find_elements(By.CSS_SELECTOR, "#JMP_MENU_SEL optgroup")
    if estado_fijo or not grupos:
        pares = [(estado_fijo, w.driver.find_element(By.ID, "JMP_MENU_SEL"))]
    else:
        pares = [(og.get_attribute("label"), og) for og in grupos]
    for estado, cont in pares:
        for o in cont.find_elements(By.TAG_NAME, "option"):
            v = o.get_attribute("value")
            label = (o.get_attribute("textContent") or "").strip()
            if v and v != "0":
                clave = f"{estado_fijo}-{v}" if estado_fijo else v
                res.append({"Estado": estado, "id": clave, "Condado": label})
    return res


def resolver(w, value):
    """Dispara el salto de un condado y devuelve la URL de destino."""
    d = w.driver
    ventana_base = d.current_window_handle
    antes = set(d.window_handles)

    # el <select> tiene el handler enganchado por jQuery -> lo disparo asi
    d.execute_script(
        "jQuery('#JMP_MENU_SEL').val(arguments[0]).trigger('change');", value)
    time.sleep(1)

    # si sale el confirm "You are now leaving...", lo acepto
    try:
        WebDriverWait(d, 3).until(EC.alert_is_present())
        d.switch_to.alert.accept()
    except Exception:
        pass
    time.sleep(3)

    nuevas = set(d.window_handles) - antes
    if nuevas:                                   # abrio en pestana nueva
        h = nuevas.pop()
        d.switch_to.window(h)
        time.sleep(2)
        url = d.current_url
        d.close()
        d.switch_to.window(ventana_base)
    else:                                        # navego en la misma pestana
        url = d.current_url
    return url


def cargar_cache():
    if not os.path.exists(config.MAPA_CSV):
        return {}
    with open(config.MAPA_CSV, encoding="utf-8-sig") as f:
        return {r["id"]: r for r in csv.DictReader(f)}


def guardar_cache(cache):
    with open(config.MAPA_CSV, "w", newline="", encoding="utf-8-sig") as f:
        wr = csv.DictWriter(f, fieldnames=COLUMNAS)
        wr.writeheader()
        wr.writerows(cache.values())


def _resolver_menu(w, menu_url, opciones, cache, forzar, progreso):
    nuevos = 0
    for op in opciones:
        if not forzar and op["id"] in cache and cache[op["id"]].get("Dominio"):
            continue
        if progreso:
            progreso(op["Condado"])
        try:
            w.get(menu_url)
            WebDriverWait(w.driver, 20).until(
                EC.presence_of_element_located((By.ID, "JMP_MENU_SEL")))
            op["Dominio"] = resolver(w, op["id"].split("-")[-1])
        except Exception as e:
            op["Dominio"] = f"ERROR: {e}"
        cache[op["id"]] = op
        nuevos += 1
        log(f"  NUEVO [{op['Estado']}] {op['Condado']:32s} -> {op['Dominio']}")
    return nuevos


def descubrir(forzar=False, progreso=None):
    """Actualiza mapa_condados.csv. Devuelve la lista completa de condados.

    forzar=True vuelve a resolver TODOS (no usa el cache)."""
    w = Worker("descubridor")
    try:
        cache = {} if forzar else cargar_cache()

        w.login_en(BASE_MENU)
        w.get(MENU_URL)
        WebDriverWait(w.driver, 20).until(
            EC.presence_of_element_located((By.ID, "JMP_MENU_SEL")))
        opciones = leer_opciones(w)
        nuevos = _resolver_menu(w, MENU_URL, opciones, cache, forzar, progreso)

        if nuevos:
            guardar_cache(cache)
        log(f"Menu en vivo: {len(opciones)} condados ({nuevos} resueltos ahora).")
        return [cache[op["id"]] for op in opciones if op["id"] in cache]
    finally:
        w.cerrar()


if __name__ == "__main__":
    descubrir()
