"""Descarga calles y lugares con nombre de OpenStreetMap (una consulta Overpass) para Guayaquil.

Uso:  uv run python scripts/descargar_osm.py
Datos © colaboradores de OpenStreetMap, licencia ODbL.
"""

import sys

from guayaquil_resiliente.ingesta.osm import descargar

if __name__ == "__main__":
    try:
        print(f"Guardado en {descargar()}")
    except RuntimeError as error:
        print(
            f"ERROR: {error}. Overpass puede estar saturado: reintente más tarde.", file=sys.stderr
        )
        sys.exit(1)
