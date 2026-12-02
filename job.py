"""Corre una busqueda sin interfaz (para contenedor / Fargate).

    python job.py --estado FL --condados "Alachua,Baker" --desde 2026-11-01 --hasta 2026-11-30 --navegadores 2

Usuario y clave de RealAuction: variables RA_USER y RA_PASS.
Datos (taxdeed.db): carpeta TAXDEED_DATA_DIR. Si S3_BUCKET esta definida, la base y un
resumen JSON se suben a s3://S3_BUCKET/<S3_PREFIX>/<fecha-hora>/ al terminar.
"""
import argparse
import json
import os
import sys
from datetime import date, datetime

from taxdeed import config, db
from taxdeed.scraper import ejecutar
from taxdeed.sitios import cargar_sitios


def _fecha(txt):
    return datetime.strptime(txt, "%Y-%m-%d").date()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--estado", default="")
    p.add_argument("--condados", default="", help="nombres separados por coma (vacio = todos)")
    p.add_argument("--desde", type=_fecha, default=date.today())
    p.add_argument("--hasta", type=_fecha, default=None)
    p.add_argument("--navegadores", type=int, default=1)
    p.add_argument("--parte", default="1/1",
                   help="i/n: este contenedor toma los condados i, i+n, i+2n... de la lista")
    p.add_argument("--completo", action="store_true", help="bajar tambien lo que ya esta en la base")
    a = p.parse_args()

    sitios = cargar_sitios()
    if a.estado:
        sitios = [s for s in sitios if s["Estado"].upper() == a.estado.upper()]
    if a.condados:
        quiero = {c.strip().lower() for c in a.condados.split(",") if c.strip()}
        sitios = [s for s in sitios if s["Condado"].lower() in quiero]
    i, n = (int(x) for x in a.parte.split("/"))
    sitios = sorted(sitios, key=lambda s: (s["Estado"], s["Condado"]))[i - 1::n]
    if not sitios:
        print("No hay condados que coincidan", file=sys.stderr)
        return 2
    hasta = a.hasta or a.desde
    print(f"{len(sitios)} condados, {a.desde} -> {hasta}, {a.navegadores} navegador(es)", flush=True)

    filas, resumenes = ejecutar(sitios, a.desde, hasta, n_navegadores=a.navegadores,
                                incremental=not a.completo)
    resumen = {"condados": resumenes, "propiedades": len(filas)}
    print(json.dumps(resumen, ensure_ascii=False, indent=2, default=str), flush=True)

    destino = os.path.join(config.BASE_DIR, "resumen_ultimo.json")
    with open(destino, "w", encoding="utf-8") as f:
        json.dump(resumen, f, ensure_ascii=False, indent=2, default=str)

    bucket = os.environ.get("S3_BUCKET")
    if bucket:
        import boto3
        s3 = boto3.client("s3")
        pref = f"{os.environ.get('S3_PREFIX', 'scrapes')}/{datetime.utcnow():%Y%m%d-%H%M%S}"
        s3.upload_file(config.DB, bucket, f"{pref}/taxdeed.db")
        s3.upload_file(destino, bucket, f"{pref}/resumen.json")
        print(f"subido a s3://{bucket}/{pref}/", flush=True)

    fallos = [r for r in resumenes if str(r.get("Estatus", "")).startswith(("fallo", "sin acceso", "detenido"))]
    return 1 if fallos and len(fallos) == len(resumenes) else 0


if __name__ == "__main__":
    sys.exit(main())
