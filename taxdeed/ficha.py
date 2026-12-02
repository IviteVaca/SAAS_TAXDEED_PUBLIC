"""Ficha tecnica para mostrarle a un cliente.

Sale un archivo HTML limpio, que se abre en el navegador y se puede imprimir o
guardar como PDF (Ctrl+P). No lleva nada interno: ni FEMA, ni decisiones, ni
margenes, ni de donde salio el dato. Solo lo que el cliente necesita ver:

    foto  |  ID de la propiedad  |  precio de inicio  |  assessed value

La foto se elige en la misma ficha (si hay mas de una) y queda incrustada en el
archivo, asi se ve aunque no haya internet.
"""
import json
import os
import webbrowser
from datetime import date, datetime

from . import analisis as A, config, fema, fotos

PLANTILLA = """<!doctype html>
<html lang="es"><head><meta charset="utf-8">
<title>__TITULO__</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
 :root{--tinta:#12243A;--suave:#6B7A8D;--linea:#DCE3EC;--acento:#0D47A1;--fondo:#F4F6F9}
 *{box-sizing:border-box}
 body{margin:0;background:var(--fondo);color:var(--tinta);
      font-family:"Segoe UI",Helvetica,Arial,sans-serif}
 .hoja{max-width:940px;margin:0 auto;padding:26px 20px 60px}
 h1{font-size:26px;margin:0 0 2px}
 .sub{color:var(--suave);font-size:14px;margin-bottom:22px}
 .barra{position:sticky;top:0;background:var(--fondo);padding:10px 0;z-index:5;
        border-bottom:1px solid var(--linea);margin-bottom:18px}
 button{font:inherit;font-size:14px;padding:8px 16px;border-radius:7px;cursor:pointer;
        border:1px solid var(--acento);background:var(--acento);color:#fff}
 .tarjeta{background:#fff;border:1px solid var(--linea);border-radius:12px;overflow:hidden;
          margin-bottom:22px;box-shadow:0 1px 4px rgba(18,36,58,.07);page-break-inside:avoid}
 .foto{width:100%;height:340px;object-fit:cover;background:#E9EDF2;display:block}
 .sinfoto{height:340px;display:flex;align-items:center;justify-content:center;
          color:var(--suave);background:#E9EDF2;font-size:15px}
 .tabs{display:flex;gap:6px;padding:8px 14px 0;flex-wrap:wrap}
 .tabs button{background:#fff;color:var(--acento);border-color:var(--linea);
              font-size:12px;padding:4px 10px}
 .tabs button.on{background:var(--acento);color:#fff;border-color:var(--acento)}
 .cuerpo{padding:16px 20px 20px}
 .ref{color:var(--suave);font-size:12px;letter-spacing:.06em;text-transform:uppercase}
 .dir{font-size:19px;font-weight:600;margin:2px 0 14px}
 .cifras{display:flex;gap:14px;flex-wrap:wrap}
 .cifra{flex:1 1 200px;border:1px solid var(--linea);border-radius:10px;padding:12px 14px}
 .cifra .l{color:var(--suave);font-size:11px;letter-spacing:.06em;text-transform:uppercase}
 .cifra .v{font-size:23px;font-weight:700;margin-top:3px}
 .cifra.inicio .v{color:#1B6E33}
 .cifra.valor .v{color:var(--acento)}
 .pie{color:var(--suave);font-size:12px;margin-top:14px;border-top:1px solid var(--linea);
      padding-top:10px}
 @media print{
   body{background:#fff}
   .barra,.tabs{display:none}
   .hoja{max-width:none;padding:0}
   .tarjeta{box-shadow:none;margin-bottom:14px}
   .foto,.sinfoto{height:300px}
 }
</style></head><body>
<div class="hoja">
 <div class="barra"><button onclick="window.print()">Imprimir o guardar como PDF</button></div>
 <h1>__TITULO__</h1>
 <div class="sub">__SUB__</div>
 <div id="lista"></div>
 <div class="pie">__PIE__</div>
</div>
<script>
const props = __DATOS__;
const lista = document.getElementById('lista');
props.forEach((p, i) => {
  const d = document.createElement('div');
  d.className = 'tarjeta';
  const tabs = p.fotos.length > 1
    ? `<div class="tabs">${p.fotos.map((f, j) =>
        `<button data-p="${i}" data-f="${j}" class="${j === 0 ? 'on' : ''}">${f.titulo}</button>`
       ).join('')}</div>` : '';
  const foto = p.fotos.length
    ? `<img class="foto" id="foto${i}" src="${p.fotos[0].src}" alt="">`
    : `<div class="sinfoto">Sin foto disponible de esta propiedad</div>`;
  d.innerHTML = foto + tabs + `<div class="cuerpo">
      <div class="ref">${p.ref_etiqueta}: ${p.ref}</div>
      <div class="dir">${p.titulo}</div>
      <div class="cifras">
        <div class="cifra inicio"><div class="l">Precio de inicio</div><div class="v">${p.bid}</div></div>
        <div class="cifra valor"><div class="l">Assessed value</div><div class="v">${p.assessed}</div></div>
        ${p.extra ? `<div class="cifra"><div class="l">${p.extra_l}</div><div class="v">${p.extra}</div></div>` : ''}
      </div></div>`;
  lista.appendChild(d);
});
document.querySelectorAll('.tabs button').forEach(b => b.onclick = () => {
  const i = b.dataset.p, j = +b.dataset.f;
  document.getElementById('foto' + i).src = props[i].fotos[j].src;
  b.parentNode.querySelectorAll('button').forEach(o => o.classList.remove('on'));
  b.classList.add('on');
});
</script></body></html>
"""

PIE = ("Assessed value es el valor fiscal que le asigna el condado, no un precio de mercado ni "
       "una tasacion. El precio de inicio es el minimo de la subasta. Las fotos son de archivos "
       "publicos (Google / Esri) y pueden no ser del dia.")


def _datos(fila, mostrar_direccion=True, mostrar_fecha=True, incrustar=True):
    xy = fila.get("_xy") or fema.coordenadas(fila, buscar=True)
    if xy and "_xy" not in fila:
        fila["_xy"] = xy
    direccion = (fila.get("Property Address") or "").strip()
    ref = fila.get("Parcel ID") or fila.get("Case Number") or fila.get("AID") or ""
    fecha = fila.get("_fecha")
    if not fecha:
        fecha = A.fecha_subasta(fila)
    return {
        "ref_etiqueta": "Parcel ID" if fila.get("Parcel ID") else "Referencia",
        "ref": ref,
        "titulo": (direccion if mostrar_direccion and direccion
                   else f'{A.nombre_corto(fila.get("Condado"))}, {fila.get("Estado", "")}'),
        "bid": A.fmt_dinero(A.dinero(fila.get("Opening Bid"))) or "a consultar",
        "assessed": A.fmt_dinero(A.dinero(fila.get("Assessed Value"))) or "no publicado",
        "extra_l": "Fecha de subasta",
        "extra": (fecha.strftime("%d/%m/%Y") if (fecha and mostrar_fecha) else ""),
        "fotos": fotos.para_ficha(fila, xy, incrustar),
    }


def construir(filas, ruta=None, titulo="Propiedades seleccionadas",
              mostrar_direccion=True, mostrar_fecha=True, incrustar=True, progreso=None):
    """Escribe la ficha y devuelve (ruta, cuantas_con_foto)."""
    datos = []
    for i, r in enumerate(filas, 1):
        datos.append(_datos(r, mostrar_direccion, mostrar_fecha, incrustar))
        if progreso:
            try:
                progreso(i, len(filas))
            except Exception:
                pass
    con_foto = sum(1 for d in datos if d["fotos"])
    sub = f"{len(datos)} propiedad{'es' if len(datos) != 1 else ''} · {date.today():%d/%m/%Y}"
    html = (PLANTILLA.replace("__DATOS__", json.dumps(datos, ensure_ascii=False))
                     .replace("__TITULO__", titulo)
                     .replace("__SUB__", sub)
                     .replace("__PIE__", PIE))
    if not ruta:
        os.makedirs(config.FICHAS_DIR, exist_ok=True)
        ruta = os.path.join(config.FICHAS_DIR,
                            f"ficha_{datetime.now():%Y%m%d_%H%M%S}.html")
    with open(ruta, "w", encoding="utf-8") as f:
        f.write(html)
    return os.path.abspath(ruta), con_foto


def abrir(ruta):
    webbrowser.open("file:///" + os.path.abspath(ruta).replace("\\", "/"))
