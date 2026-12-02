import os
import re
from datetime import datetime
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from . import config, analisis
from .utils import log

# Columnas que se exportan: las del sitio + las calculadas para decidir
COLS_EXCEL = config.CAMPOS + [analisis.COL_RATIO, analisis.COL_MARGEN, analisis.COL_DIAS,
                              analisis.COL_RIESGO, analisis.COL_DECISION, analisis.COL_MOTIVO,
                              analisis.COL_ESTATUS]
_CABECERA = Font(bold=True, color="FFFFFF")
_FONDO = PatternFill("solid", fgColor="1565C0")


def _nombre_hoja_unico(wb, base):
    base = re.sub(r'[\[\]:*?/\\]', '-', base)[:28]
    nombre, i = base, 1
    while nombre in wb.sheetnames:
        i += 1
        nombre = f"{base[:25]}_{i}"
    return nombre


def _libro():
    if os.path.exists(config.LIBRO):
        return load_workbook(config.LIBRO)
    wb = Workbook()
    wb.active.title = "info"
    wb.active["A1"] = "Libro de busquedas TaxDeed"
    return wb


def _cabecera(ws, fila, nombres):
    for j, c in enumerate(nombres, start=1):
        cel = ws.cell(fila, j, c)
        cel.font, cel.fill = _CABECERA, _FONDO


def _tabla(ws, fila, filas):
    _cabecera(ws, fila, COLS_EXCEL)
    for r in filas:
        fila += 1
        for j, c in enumerate(COLS_EXCEL, start=1):
            ws.cell(fila, j, r.get(c, ""))
    anchos = {analisis.COL_MOTIVO: 60, analisis.COL_RIESGO: 22, "Legal Description": 50, "Property Address": 35, "URL": 30, "Condado": 20,
              "Fecha Subasta": 26, "Hora Subasta": 22}
    for j, c in enumerate(COLS_EXCEL, start=1):
        ws.column_dimensions[ws.cell(1, j).column_letter].width = anchos.get(c, 15)


def guardar_resultados(todas, resumenes, desde, hasta, estados):
    """Agrega una hoja nueva (dia + resumen) al libro, sin borrar lo anterior."""
    wb = _libro()
    ahora = datetime.now()
    resumen_txt = (f"Busqueda {ahora:%Y-%m-%d %H:%M} | Estados: {','.join(sorted(estados))} | "
                   f"Condados: {len(resumenes)} | "
                   f"Desde {desde.strftime('%m/%d/%Y') if desde else '-'} "
                   f"Hasta {hasta.strftime('%m/%d/%Y') if hasta else 'sin limite'} | "
                   f"Props: {len(todas)}")
    base = f"{ahora:%Y-%m-%d %H%M} {','.join(sorted(estados))}"
    ws = wb.create_sheet(_nombre_hoja_unico(wb, base))

    ws["A1"] = resumen_txt
    r = 3
    ws.cell(r, 1, "Resumen por condado:"); r += 1
    _cabecera(ws, r, ("Estado", "Condado", "Estatus", "Props"))
    r += 1
    for x in resumenes:
        ws.cell(r, 1, x["Estado"]); ws.cell(r, 2, x["Condado"])
        ws.cell(r, 3, x["Estatus"]); ws.cell(r, 4, x["Propiedades"]); r += 1
    _tabla(ws, r + 1, todas)

    wb.save(config.LIBRO)
    log(f"\nGuardado en hoja '{ws.title}' del libro {config.LIBRO}")
    return ws.title


def exportar_vista(filas, descripcion):
    """Guarda solo lo que se esta viendo (filtrado) en una hoja nueva."""
    wb = _libro()
    ahora = datetime.now()
    ws = wb.create_sheet(_nombre_hoja_unico(wb, f"{ahora:%Y-%m-%d %H%M} vista"))
    ws["A1"] = f"Vista filtrada {ahora:%Y-%m-%d %H:%M} | {len(filas)} propiedades | {descripcion}"
    _tabla(ws, 3, filas)
    wb.save(config.LIBRO)
    return ws.title


def listar_busquedas():
    """Hojas del libro que tienen una tabla de propiedades."""
    if not os.path.exists(config.LIBRO):
        return []
    wb = load_workbook(config.LIBRO, read_only=True)
    try:
        return [n for n in wb.sheetnames if n != "info"]
    finally:
        wb.close()


def leer_busqueda(hoja):
    """Devuelve (filas, resumenes) de una hoja guardada."""
    wb = load_workbook(config.LIBRO, read_only=True)
    try:
        filas_xl = list(wb[hoja].iter_rows(values_only=True))
    finally:
        wb.close()
    filas, resumenes, cab, modo = [], [], None, None
    for fila in filas_xl:
        vals = ["" if v is None else v for v in fila]
        if not any(vals):
            continue
        primero = str(vals[0])
        if primero == "Estado" and len(vals) > 3 and vals[2] == "Estatus":
            modo = "resumen"
            continue
        if primero == "Estado" and "AID" in vals:
            cab, modo = [str(v) for v in vals], "tabla"
            continue
        if modo == "resumen" and len(vals) >= 4:
            resumenes.append({"Estado": vals[0], "Condado": vals[1], "Estatus": vals[2],
                              "Propiedades": vals[3]})
        elif modo == "tabla" and cab:
            filas.append({c: str(v) for c, v in zip(cab, vals) if c})
    return filas, resumenes
