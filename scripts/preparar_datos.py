"""Primer uso en un equipo nuevo: descarga los datos públicos y arma el inventario local.

Uso:
    uv run python scripts/preparar_datos.py            # omite lo que ya existe
    uv run python scripts/preparar_datos.py --forzar   # rehace todo

Tarda unos 30–40 minutos la primera vez (las mareas del INOCAR se piden con pausas para no
cargar su servidor). Los datos quedan en datos/ y NO se suben a Git. La lluvia satelital (NASA
IMERG) necesita EARTHDATA_TOKEN en API.env; sin él, ese paso se omite y el resto funciona.
"""

from __future__ import annotations

import argparse
import subprocess
import sys

from guayaquil_resiliente.configuracion import (
    ORIGINALES,
    RAIZ,
    RUTA_INVENTARIO,
    RUTA_TOPONIMOS,
    RUTA_TOPONIMOS_OSM,
)

# (descripción, argumentos del script, archivo o carpeta que indica que ya se hizo)
PASOS = [
    ("Capas municipales para ubicar lugares (geoportal, solo lectura)",
     ["scripts/descargar_capas_municipales.py", "--capas", "4", "5", "9", "20", "21"],
     ORIGINALES / "municipio"),
    ("Calles de OpenStreetMap", ["scripts/descargar_osm.py"], RUTA_TOPONIMOS_OSM),
    ("Diccionario de topónimos", ["scripts/construir_toponimos.py"], RUTA_TOPONIMOS),
    ("Capas públicas de SEGURA EP", ["scripts/descargar_capas_segura_ep.py"],
     ORIGINALES / "segura_ep"),
    ("Inventario de eventos (SEGURA EP + prensa)", ["scripts/importar_fuentes_publicas.py"],
     RUTA_INVENTARIO),
    ("Resto: INAMHI, mareas INOCAR, IMERG, modelo y sitio",
     ["scripts/actualizar_todo.py", "--forzar", "--sin-aviso"], None),
]  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--forzar", action="store_true")
    args = p.parse_args(argv)
    fallos = 0
    for i, (texto, comando, hecho) in enumerate(PASOS, 1):
        if hecho is not None and hecho.exists() and not args.forzar:
            print(f"[{i}/{len(PASOS)}] {texto}: ya existe, se omite.")
            continue
        print(f"[{i}/{len(PASOS)}] {texto}…", flush=True)
        r = subprocess.run([sys.executable, *comando], cwd=RAIZ, check=False)
        if r.returncode != 0:
            fallos += 1
            print(f"    No se completó (código {r.returncode}); se sigue con el resto.")
    if fallos:
        print(f"Terminado con {fallos} pasos incompletos: vuelva a ejecutar más tarde.")
    else:
        print("Listo. Los registros nuevos esperan revisión humana en «Revisar pendientes».")
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
