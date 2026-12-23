"""Lluvia satelital NASA GPM IMERG para Guayaquil (estimación ≈10 km; requiere cuenta Earthdata).

Uso:
    uv run python scripts/actualizar_imerg.py --probar          # una consulta de prueba
    uv run python scripts/actualizar_imerg.py                   # últimos días + fechas de eventos
    uv run python scripts/actualizar_imerg.py --max 1000        # más consultas por ejecución

- Media hora (producto «tardío», ≈14 h de latencia) para los últimos días y para los días con
  reportes que tienen hora.
- Diario para todas las fechas del inventario y sus 3 días previos (lluvia antecedente).
Cada ejecución hace como máximo `--max` consultas a la NASA; la tarea diaria completa el resto.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, datetime, timedelta

from guayaquil_resiliente.configuracion import ZONA_HORARIA
from guayaquil_resiliente.ingesta import nasa_imerg
from guayaquil_resiliente.inventario.almacenamiento import Almacen


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--probar", action="store_true", help="Una sola consulta para verificar acceso.")
    p.add_argument("--dias-recientes", type=int, default=3)
    p.add_argument("--hilos", type=int, default=1, help="Descargas simultáneas (máx. 6).")
    p.add_argument("--solo-diario", action="store_true", help="No pedir datos de media hora.")
    p.add_argument(
        "--historico",
        metavar="AAAA-MM-DD",
        help="Lluvia diaria de TODOS los días desde esa fecha (necesaria para el modelo: los días "
        "sin reportes también cuentan).",
    )
    p.add_argument("--max", type=int, default=300, help="Consultas a la NASA por ejecución.")
    args = p.parse_args(argv)

    if nasa_imerg.credenciales_disponibles() is None:
        print(
            "Sin credenciales de NASA Earthdata: se omite IMERG. Complete EARTHDATA_USUARIO y "
            "EARTHDATA_CONTRASENA en .env (ver documentacion/nasa_earthdata.md).",
            file=sys.stderr,
        )
        return 2
    hoy = datetime.now(ZONA_HORARIA).date()
    if args.probar:
        prod = nasa_imerg.PRODUCTOS[("dia", "tardia")]
        dia = hoy - timedelta(days=3)
        inicio = datetime(dia.year, dia.month, dia.day, tzinfo=ZONA_HORARIA)
        granulos = nasa_imerg.buscar_granulos(prod, inicio, inicio + timedelta(hours=12))
        if not granulos:
            print("El catálogo de la NASA no devolvió archivos para la prueba.", file=sys.stderr)
            return 1
        try:
            filas = nasa_imerg.ClienteIMERG().descargar(granulos[0])
        except nasa_imerg.ErrorIMERG as error:
            print(f"ERROR: {error}", file=sys.stderr)
            return 1
        valores = [f["precipitacion_mm"] for f in filas]
        print(f"Acceso correcto. {granulos[0].titulo}: {len(filas)} celdas; mm = {valores}")
        return 0

    with Almacen() as almacen:
        registros = [r for r in almacen.leer() if not r.descartado]
    fechas_evento = {r.fecha_hora_corte.date() for r in registros}
    con_hora = {r.fecha_hora_corte.date() for r in registros if r.resolucion_temporal != "dia"}
    recientes = {hoy - timedelta(days=i) for i in range(args.dias_recientes + 1)}

    media_hora = sorted(recientes | {d - timedelta(days=k) for d in con_hora for k in range(4)})
    diarios = sorted({d - timedelta(days=k) for d in fechas_evento for k in range(4)} | recientes)
    if args.historico:
        desde = date.fromisoformat(args.historico)
        diarios = sorted(
            set(diarios) | {desde + timedelta(days=i) for i in range((hoy - desde).days)}
        )
    print(
        f"Pidiendo media hora para {len(media_hora)} días y diarios para {len(diarios)} días "
        f"(máx. {args.max} consultas)."
    )
    if args.solo_diario:
        media_hora = []
    r1 = nasa_imerg.actualizar(
        "media_hora", media_hora, nasa_imerg.RUTA_MEDIA_HORARIA, max_solicitudes=args.max
    )
    restante = max(0, args.max - r1["solicitudes"])
    r2 = nasa_imerg.actualizar(
        "dia", diarios, nasa_imerg.RUTA_DIARIA, max_solicitudes=restante, hilos=min(args.hilos, 6)
    )
    for nombre, r in (("media hora", r1), ("diaria", r2)):
        print(f"IMERG {nombre}: {r['solicitudes']} consultas, {r['filas_nuevas']} filas nuevas.")
        for e in r["errores"]:
            print(f"  ERROR: {e}", file=sys.stderr)
    return (
        1
        if (r1["errores"] or r2["errores"]) and not (r1["filas_nuevas"] or r2["filas_nuevas"])
        else 0
    )


if __name__ == "__main__":
    sys.exit(main())
