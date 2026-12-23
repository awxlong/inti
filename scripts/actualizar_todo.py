"""Actualiza todas las fuentes y avisa si hay algo que revisar (lo ejecuta la tarea programada).

Uso:
    uv run python scripts/actualizar_todo.py            # solo los pasos a los que les toca
    uv run python scripts/actualizar_todo.py --forzar   # todos los pasos ahora
    uv run python scripts/actualizar_todo.py --sin-aviso
"""

from __future__ import annotations

import argparse
import sys

from guayaquil_resiliente.aplicacion.actualizacion import actualizar, notificar, texto_notificacion


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--forzar", action="store_true")
    p.add_argument("--sin-aviso", action="store_true")
    args = p.parse_args(argv)
    r = actualizar(forzar=args.forzar)
    for paso in r["pasos"]:
        marca = "omitido" if paso["omitido"] else ("ok" if paso["ok"] else "ERROR")
        print(f"{paso['nombre']:>10}: {marca} {paso['mensaje']}")
    print(f"Pendientes: {r['pendientes']}")
    aviso = texto_notificacion(r)
    if aviso and not args.sin_aviso:
        notificar(aviso)
    return 0 if all(x["ok"] for x in r["pasos"]) else 1


if __name__ == "__main__":
    sys.exit(main())
