"""Descarga de solo lectura de las capas públicas del visor de riesgos de SEGURA EP.

Uso:
    uv run python scripts/descargar_capas_segura_ep.py --solo-metadatos
    uv run python scripts/descargar_capas_segura_ep.py

Los originales quedan en datos/originales/segura_ep/AAAA-MM-DD/<capa>/ (ignorado por Git).
Licencia no declarada: no redistribuir los datos crudos sin autorización de SEGURA EP.
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime

from guayaquil_resiliente.configuracion import ZONA_HORARIA
from guayaquil_resiliente.ingesta.arcgis_rest import ClienteArcGIS, ErrorArcGIS
from guayaquil_resiliente.ingesta.segura_ep import CAPAS_SEGURA, CARPETA_SEGURA


def main(argv: list[str] | None = None) -> int:
    analizador = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    analizador.add_argument("--capas", nargs="*", default=list(CAPAS_SEGURA))
    analizador.add_argument("--solo-metadatos", action="store_true")
    args = analizador.parse_args(argv)
    hoy = datetime.now(ZONA_HORARIA)
    errores = 0
    for nombre in args.capas:
        capa = CAPAS_SEGURA[nombre]
        cliente = ClienteArcGIS(capa.url_servicio)
        try:
            m = cliente.metadatos_capa(capa.capa_id)
            n = cliente.contar(capa.capa_id)
            print(f"{nombre}: {m.get('name')} — {m.get('geometryType')} — {n} entidades")
            if not args.solo_metadatos:
                destino = CARPETA_SEGURA / hoy.date().isoformat() / nombre
                r = cliente.descargar_capa(capa.capa_id, destino, ahora=hoy)
                print(f"   guardada en {r.ruta_datos} (sha256 {r.sha256[:12]}…)")
        except ErrorArcGIS as error:
            errores += 1
            print(f"   ERROR en {nombre}: {error}", file=sys.stderr)
        time.sleep(1)  # cortesía con el servidor
    return 1 if errores else 0


if __name__ == "__main__":
    sys.exit(main())
