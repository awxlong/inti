"""Importa las evaluaciones de recomendaciones hechas en el sitio (archivo JSON exportado).

Uso:
    uv run python scripts/importar_evaluaciones_sitio.py ~/Downloads/evaluaciones_plan_*.json

Después, el ciclo semanal (`scripts/ciclo_semanal_plan.py`) las incluye en los pesos de las
acciones, los ejemplos para el modelo y los pares de preferencia.
"""

from __future__ import annotations

import sys
from pathlib import Path

from guayaquil_resiliente.analisis import plan_vigilancia as pv
from guayaquil_resiliente.aplicacion.importar_evaluaciones import importar, leer_exportacion


def main(rutas: list[str]) -> int:
    if not rutas:
        print(__doc__)
        return 2
    with pv.RegistroPlanes() as reg:
        for ruta in rutas:
            try:
                c = importar(leer_exportacion(Path(ruta)), reg)
            except (OSError, ValueError) as error:
                print(f"{ruta}: no se pudo leer ({error}).", file=sys.stderr)
                continue
            print(
                f"{ruta}: {c['importadas']} importadas ({c['con_resultado']} con resultado), "
                f"{c['repetidas']} ya estaban, {c['rechazadas']} rechazadas."
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
