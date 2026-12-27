"""Genera los datos del sitio estático en sitio/datos/datos.js (CLAUDE.md §14).

Uso:
    uv run python scripts/exportar_sitio.py              # solo registros revisados (publicable)
    uv run python scripts/exportar_sitio.py --borrador   # incluye sin revisar; SOLO uso local

Luego abra sitio/index.html en el navegador (no necesita servidor).
"""

import argparse
import sys

from guayaquil_resiliente.analisis.plan_vigilancia import RUTA_PLANES
from guayaquil_resiliente.analisis.pronostico import ModeloPronostico
from guayaquil_resiliente.aplicacion.exportar_sitio import CARPETA_SITIO, exportar
from guayaquil_resiliente.inventario.almacenamiento import Almacen

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument(
        "--borrador",
        action="store_true",
        help="Incluye registros sin revisión humana (no publicar).",
    )
    args = p.parse_args()
    with Almacen() as almacen:
        registros = almacen.leer()
    d = exportar(
        registros, args.borrador, modelo=ModeloPronostico.cargar(), ruta_planes=RUTA_PLANES
    )
    e = d["estadisticas"]
    print(
        f"Modo {d['modo']}: {e['n_registros']} registros, {e['n_puntos']} puntos, "
        f"{e['n_sin_ubicacion']} sin ubicación; descargas con {d['descargas']['n']} "
        f"registros publicables. Marea: {'sí' if d['mareas'].get('disponible') else 'no'}."
    )
    print(f"Recomendaciones experimentales (plan.html): datos {d['plan_modo']}.")
    print(f"Abra {CARPETA_SITIO / 'index.html'}")
    sys.exit(0)
