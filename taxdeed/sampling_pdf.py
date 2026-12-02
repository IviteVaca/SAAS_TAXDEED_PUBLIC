"""Exporta los LOTES (terrenos vacantes) del sampling a un PDF con imagenes e info."""
import io
import json
import os

from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.lib.colors import HexColor
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Image as RLImage, Table, TableStyle,
    PageBreak, HRFlowable,
)
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_LEFT, TA_CENTER

from . import sampling_db as sdb, config

AZUL = HexColor("#1565C0")
AZUL_OSC = HexColor("#0D47A1")
GRIS_CLARO = HexColor("#F1F5FB")
BORDE = HexColor("#C8D8EE")

TIPOS_LOTE = (
    "terreno vacante", "terreno", "lote", "vacant", "land",
)


def _es_lote(reg):
    tipo = (reg.get("tipo_propiedad") or "").lower()
    for t in TIPOS_LOTE:
        if t in tipo:
            return True
    return False


def _styles():
    ss = getSampleStyleSheet()
    ss.add(ParagraphStyle("Titulo", parent=ss["Title"], fontSize=18, textColor=AZUL_OSC,
                          spaceAfter=6))
    ss.add(ParagraphStyle("Subtitulo", parent=ss["Heading2"], fontSize=13, textColor=AZUL,
                          spaceAfter=4, spaceBefore=10))
    ss.add(ParagraphStyle("Campo", parent=ss["Normal"], fontSize=9, leading=13))
    ss.add(ParagraphStyle("CampoNeg", parent=ss["Normal"], fontSize=9, leading=13,
                          textColor=AZUL_OSC))
    ss.add(ParagraphStyle("Nota", parent=ss["Normal"], fontSize=8, leading=11,
                          textColor=HexColor("#5B6B80")))
    ss.add(ParagraphStyle("Centro", parent=ss["Normal"], alignment=TA_CENTER, fontSize=8,
                          textColor=HexColor("#5B6B80")))
    return ss


def _fmt_dinero(v):
    if v is None:
        return ""
    try:
        return f"${float(v):,.2f}"
    except (ValueError, TypeError):
        return str(v)


def _campo(lbl, val, ss):
    if not val or str(val).strip() in ("", "None"):
        return None
    return Paragraph(f"<b>{lbl}:</b>  {val}", ss["Campo"])


def _generar_lote(reg, ss, elements):
    """Agrega un lote al PDF."""
    parcel = reg.get("parcel_id") or "Sin ID"
    calif = reg.get("calificacion") or ""
    titulo = f"{parcel}"
    if calif:
        titulo += f"  —  Calificación: {calif}"

    elements.append(Paragraph(titulo, ss["Subtitulo"]))
    elements.append(HRFlowable(width="100%", thickness=1, color=BORDE, spaceAfter=6))

    campos = [
        ("Parcel ID", reg.get("parcel_id")),
        ("Condado", reg.get("condado")),
        ("Estado", reg.get("estado")),
        ("Dirección", reg.get("direccion")),
        ("Tipo de propiedad", reg.get("tipo_propiedad")),
        ("Calificación", reg.get("calificacion")),
        ("Valor comercial de zona", _fmt_dinero(reg.get("valor_zona"))),
        ("Ocupación", reg.get("ocupacion")),
        ("Condición", reg.get("condicion")),
        ("Zonificación", reg.get("zonificacion")),
        ("Año de construcción", reg.get("ano_construccion")),
        ("Tamaño del lote", reg.get("tamano_lote")),
        ("Tamaño estructura (sq ft)", reg.get("tamano_estructura")),
        ("HOA", reg.get("hoa")),
        ("Estado del título", reg.get("estado_titulo")),
        ("Problemas ambientales", reg.get("problemas_ambientales")),
        ("Oferta máxima", _fmt_dinero(reg.get("oferta_maxima"))),
        ("Decisión", reg.get("decision")),
    ]
    data = []
    for lbl, val in campos:
        if val and str(val).strip() not in ("", "None"):
            data.append([
                Paragraph(f"<b>{lbl}</b>", ss["CampoNeg"]),
                Paragraph(str(val), ss["Campo"]),
            ])
    if data:
        t = Table(data, colWidths=[2.2 * inch, 4.3 * inch])
        t.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ("ROWBACKGROUNDS", (0, 0), (-1, -1), [GRIS_CLARO, None]),
            ("LINEBELOW", (0, 0), (-1, -1), 0.3, BORDE),
        ]))
        elements.append(t)
        elements.append(Spacer(1, 6))

    try:
        gravs = json.loads(reg.get("gravamenes") or "[]")
    except Exception:
        gravs = []
    if gravs:
        elements.append(Paragraph("<b>Gravámenes / Liens</b>", ss["CampoNeg"]))
        gdata = [["Tipo", "Monto", "Nota"]]
        for g in gravs:
            gdata.append([g.get("tipo", ""), g.get("monto", ""), g.get("nota", "")])
        gt = Table(gdata, colWidths=[2.2 * inch, 1.2 * inch, 3.1 * inch])
        gt.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), AZUL),
            ("TEXTCOLOR", (0, 0), (-1, 0), HexColor("#FFFFFF")),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [GRIS_CLARO, None]),
            ("GRID", (0, 0), (-1, -1), 0.3, BORDE),
        ]))
        elements.append(gt)
        elements.append(Spacer(1, 6))

    comps = (reg.get("ventas_comparables") or "").strip()
    if comps:
        elements.append(Paragraph("<b>Ventas comparables:</b>", ss["CampoNeg"]))
        elements.append(Paragraph(comps.replace("\n", "<br/>"), ss["Campo"]))
        elements.append(Spacer(1, 4))

    notas = (reg.get("notas") or "").strip()
    if notas:
        elements.append(Paragraph("<b>Notas:</b>", ss["CampoNeg"]))
        elements.append(Paragraph(notas.replace("\n", "<br/>"), ss["Campo"]))
        elements.append(Spacer(1, 4))

    imgs = reg.get("_imagenes") or []
    if imgs:
        elements.append(Paragraph(f"<b>Imágenes ({len(imgs)})</b>", ss["CampoNeg"]))
        elements.append(Spacer(1, 4))
        for i, blob in enumerate(imgs):
            if not blob:
                continue
            try:
                buf = io.BytesIO(blob)
                from PIL import Image as PILImage
                pimg = PILImage.open(buf)
                w, h = pimg.size
                max_w = 5.5 * inch
                max_h = 4.0 * inch
                ratio = min(max_w / w, max_h / h, 1.0)
                disp_w = w * ratio
                disp_h = h * ratio
                buf.seek(0)
                rl_img = RLImage(buf, width=disp_w, height=disp_h)
                elements.append(rl_img)
                elements.append(Paragraph(f"Imagen {i + 1}", ss["Centro"]))
                elements.append(Spacer(1, 6))
            except Exception:
                elements.append(Paragraph(f"(imagen {i + 1} no se pudo cargar)", ss["Nota"]))


def generar_pdf(ruta_salida=None):
    """Genera el PDF con todos los lotes del sampling. Devuelve la ruta del archivo."""
    if ruta_salida is None:
        ruta_salida = config.ruta("sampling_lotes.pdf")

    sdb.iniciar()
    todos = sdb.listar()
    lotes_ids = []
    for r in todos:
        reg_full = sdb.cargar(r["id"])
        if reg_full and _es_lote(reg_full):
            lotes_ids.append(r["id"])

    if not lotes_ids:
        raise ValueError("No hay lotes (terrenos vacantes) en el sampling.")

    ss = _styles()
    elements = []

    elements.append(Paragraph("Reporte de Lotes — Sampling Due Diligence", ss["Titulo"]))
    elements.append(Paragraph(
        f"Total de lotes: {len(lotes_ids)}  |  Generado: {__import__('datetime').datetime.now().strftime('%Y-%m-%d %H:%M')}",
        ss["Nota"]))
    elements.append(HRFlowable(width="100%", thickness=2, color=AZUL, spaceAfter=12))

    for i, lid in enumerate(lotes_ids):
        reg = sdb.cargar(lid)
        if not reg:
            continue
        if i > 0:
            elements.append(PageBreak())
        _generar_lote(reg, ss, elements)

    doc = SimpleDocTemplate(
        ruta_salida, pagesize=letter,
        leftMargin=0.75 * inch, rightMargin=0.75 * inch,
        topMargin=0.75 * inch, bottomMargin=0.75 * inch,
        title="Sampling Lotes",
        author="TaxDeed System",
    )
    doc.build(elements)
    return ruta_salida
