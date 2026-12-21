"""Descarga de solo lectura de las capas del geoportal municipal (CLAUDE.md §4, Fase 1).

Uso:
    uv run python scripts/descargar_capas_municipales.py --solo-metadatos
    uv run python scripts/descargar_capas_municipales.py --capas 4 5 9 20 21
    uv run python scripts/descargar_capas_municipales.py            # todas (≈180 000 entidades)

Los originales quedan en datos/originales/municipio/AAAA-MM-DD/ (ignorado por Git) con su hash
SHA-256 y procedencia. La licencia no está declarada: no redistribuir sin autorización.
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime

from guayaquil_resiliente.configuracion import URL_GEOPORTAL, ZONA_HORARIA
from guayaquil_resiliente.ingesta.arcgis_rest import ClienteArcGIS, ErrorArcGIS
from guayaquil_resiliente.ingesta.municipio import CAPAS, CARPETA_MUNICIPIO


def main(argv: list[str] | None = None) -> int:
    analizador = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    analizador.add_argument("--capas", type=int, nargs="*", default=sorted(CAPAS))
    analizador.add_argument(
        "--solo-metadatos",
        action="store_true",
        help="Muestra nombre, tipo, CRS y conteo sin descargar entidades.",
    )
    args = analizador.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    desconocidas = set(args.capas) - set(CAPAS)
    if desconocidas:
        print(f"Capas no catalogadas: {sorted(desconocidas)}", file=sys.stderr)
        return 2

    cliente = ClienteArcGIS(URL_GEOPORTAL)
    servicio = cliente.metadatos_servicio()
    sr = servicio.get("spatialReference", {})
    print(
        f"Servicio: SR={sr.get('latestWkid') or sr.get('wkid')}, "
        f"maxRecordCount={servicio.get('maxRecordCount')}, "
        f"copyrightText={servicio.get('copyrightText')!r}"
    )

    hoy = datetime.now(ZONA_HORARIA)
    destino = CARPETA_MUNICIPIO / hoy.date().isoformat()
    errores = 0
    for capa_id in args.capas:
        capa = CAPAS[capa_id]
        try:
            m = cliente.metadatos_capa(capa_id)
            n = cliente.contar(capa_id)
            print(
                f"[{capa_id:>2}] {m.get('name')} — {m.get('geometryType')} — {n} entidades "
                f"— paginación={m.get('advancedQueryCapabilities', {}).get('supportsPagination')}"
            )
            if args.solo_metadatos:
                continue
            r = cliente.descargar_capa(capa_id, destino, ahora=hoy)
            print(f"     guardada en {r.ruta_datos} (sha256 {r.sha256[:12]}…) [{capa.nombre}]")
        except ErrorArcGIS as error:
            errores += 1
            print(f"     ERROR en la capa {capa_id}: {error}", file=sys.stderr)
    return 1 if errores else 0


if __name__ == "__main__":
    sys.exit(main())
