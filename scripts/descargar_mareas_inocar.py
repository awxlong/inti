"""Descarga las predicciones de marea del INOCAR para Guayaquil-Río (cp=374).

Uso:
    uv run python scripts/descargar_mareas_inocar.py --desde 2023-01-01 --hasta 2027-04-30

Consulta de 3 en 3 días con pausa de 2 s, reutiliza lo ya descargado y al final escribe la serie
en datos/procesados/mareas_guayaquil_rio.parquet. Días posteriores al último publicado se omiten.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, datetime, timedelta

from guayaquil_resiliente.configuracion import ZONA_HORARIA
from guayaquil_resiliente.ingesta.inocar import (
    RUTA_SERIE,
    ClienteINOCAR,
    ErrorINOCAR,
    serie_desde_cache,
)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--desde", type=date.fromisoformat, default=date(2023, 1, 1))
    p.add_argument(
        "--hasta",
        type=date.fromisoformat,
        default=datetime.now(ZONA_HORARIA).date() + timedelta(days=120),
    )
    args = p.parse_args(argv)
    cliente = ClienteINOCAR()
    hoy = datetime.now(ZONA_HORARIA).date()
    ultimo = cliente.ultimo_dia_disponible(hoy, args.hasta)
    print(f"Último día con predicción publicada: {ultimo}")
    hasta = min(args.hasta, ultimo) if ultimo else min(args.hasta, hoy)
    extremos = []
    try:
        extremos = cliente.descargar_periodo(args.desde, hasta)
    except ErrorINOCAR as error:
        print(f"ERROR: {error}. Lo descargado hasta ahora queda en caché.", file=sys.stderr)
    serie = serie_desde_cache()
    RUTA_SERIE.parent.mkdir(parents=True, exist_ok=True)
    serie.to_parquet(RUTA_SERIE)
    print(
        f"{len(serie)} extremos de marea ({serie.fecha_hora.min()} → {serie.fecha_hora.max()})"
        f" guardados en {RUTA_SERIE}"
    )
    return 0 if extremos else 1


if __name__ == "__main__":
    sys.exit(main())
