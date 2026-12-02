"""Job: scraping de Harris County Tax Sale y guardado en la base de datos.

Uso:
    python -m taxdeed.job_hctax                  # solo listado
    python -m taxdeed.job_hctax --detalles       # listado + detalle por propiedad
    python -m taxdeed.job_hctax --detalles -w 4  # con 4 workers paralelos
"""
import argparse
import logging
import json

from . import db
from .hctax import scrape_completo

log = logging.getLogger(__name__)


def _progreso(i, total, account):
    if i % 10 == 0 or i == total:
        print(f"  Detalle {i}/{total}  ({account})")


def main():
    parser = argparse.ArgumentParser(description="Scraper Harris County Tax Sale")
    parser.add_argument("--detalles", action="store_true",
                        help="Descargar detalle (owner, taxes) de cada propiedad")
    parser.add_argument("-w", "--workers", type=int, default=6,
                        help="Workers paralelos para detalles (default: 6)")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    db.iniciar()

    print("Descargando listado de Harris County Tax Sale...")
    propiedades = scrape_completo(
        con_detalles=args.detalles,
        workers=args.workers,
        progreso=_progreso,
    )

    if not propiedades:
        print("No se encontraron propiedades.")
        return

    for_sale = [p for p in propiedades if p.get("Estatus_sitio") == "For Sale"]
    cancelled = [p for p in propiedades if p.get("Estatus_sitio") == "Cancelled"]
    print(f"\nListado: {len(propiedades)} propiedades "
          f"(For Sale: {len(for_sale)}, Cancelled: {len(cancelled)})")

    # Marcar las canceladas
    for p in cancelled:
        db.cambiar_estatus(p["Condado"], p["AID"], db.CANCELADA,
                           detalle=p.get("Estatus_sitio", ""))

    # Guardar las que están For Sale
    nuevas, cambios = db.guardar_filas(for_sale, dominio="hctax.net")
    print(f"Guardado: {nuevas} nuevas, {cambios} cambios")

    db.registrar_barrido("hctax", "TX", "Harris County Tax Sale",
                         "", "", "ok",
                         nuevas=nuevas, vistas=len(for_sale), cambios=cambios)

    if args.detalles:
        print(f"\nDetalles descargados para {len(for_sale)} propiedades.")
        con_owner = sum(1 for p in propiedades if p.get("Owner"))
        con_due = sum(1 for p in propiedades if p.get("Total_Due"))
        print(f"  Con owner: {con_owner}")
        print(f"  Con total due: {con_due}")

    print("\nEjemplo de propiedad:")
    p = for_sale[0] if for_sale else propiedades[0]
    for k in ("AID", "Property Address", "Opening Bid", "Assessed Value",
              "Fecha Subasta", "Legal Description", "Owner", "Total_Due"):
        v = p.get(k, "")
        if v:
            print(f"  {k}: {v}")

    print("\nListo. Las propiedades ahora aparecen en la app.")


if __name__ == "__main__":
    main()
