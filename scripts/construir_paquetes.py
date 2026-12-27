"""Construye los paquetes descargables para una versión de GitHub Releases (carpeta dist/).

Uso:
    uv run python scripts/construir_paquetes.py                    # sitio portátil + herramienta
    uv run python scripts/construir_paquetes.py --solo-herramienta  # sin datos locales (CI)

- El sitio portátil sale de la versión pública (`publicar_sitio.py`): solo registros revisados y
  redistribuibles. Necesita los datos locales, por eso no se construye en GitHub Actions.
- La herramienta sale de un commit (por defecto HEAD): los cambios sin confirmar NO entran.

Luego, en GitHub: Releases → «Draft a new release» → etiqueta vX.Y.Z → adjuntar los archivos de
dist/. Si se sube una etiqueta `v*`, el flujo `.github/workflows/version.yml` crea el borrador
de la versión con la herramienta; el sitio portátil se adjunta a mano.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from guayaquil_resiliente.aplicacion.paquetes import (
    cambios_sin_confirmar,
    construir_zip_herramienta,
    construir_zip_sitio,
    escribir_sumas,
    nombres_paquetes,
    version_proyecto,
)
from guayaquil_resiliente.configuracion import RAIZ

DIST = RAIZ / "dist"
CARPETA_PAQUETE = RAIZ / "paquete"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--solo-herramienta", action="store_true")
    p.add_argument("--solo-sitio", action="store_true")
    p.add_argument("--ref", default="HEAD", help="Commit o etiqueta para la herramienta.")
    p.add_argument("--salida", type=Path, default=DIST)
    args = p.parse_args(argv)

    version = version_proyecto(RAIZ)
    nombres = nombres_paquetes(version)
    hechos: list[Path] = []

    if not args.solo_sitio:
        pendientes = cambios_sin_confirmar(RAIZ)
        if pendientes and args.ref == "HEAD":
            print(f"Aviso: {len(pendientes)} archivos con cambios sin confirmar NO entran en el "
                  "paquete de la herramienta (se empaqueta el último commit).")  # fmt: skip
        z = construir_zip_herramienta(
            RAIZ, CARPETA_PAQUETE, args.salida / nombres["herramienta"], version, args.ref
        )
        hechos.append(z)

    if not args.solo_herramienta:
        sys.path.insert(0, str(RAIZ / "scripts"))
        from publicar_sitio import DESTINO, construir  # noqa: PLC0415

        datos = construir()
        n = datos["estadisticas"]["n_registros"]
        z = construir_zip_sitio(
            DESTINO, CARPETA_PAQUETE / "LEEME_SITIO.txt", args.salida / nombres["sitio"], version
        )
        hechos.append(z)
        print(f"Sitio portátil: {n} registros publicables.")

    sumas = escribir_sumas(hechos, args.salida / nombres["sumas"])
    for h in [*hechos, sumas]:
        print(f"  {h.relative_to(RAIZ) if h.is_relative_to(RAIZ) else h}  "
              f"({h.stat().st_size / 1e6:.1f} MB)")  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main())
