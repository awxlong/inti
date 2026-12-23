"""Importa al inventario las fuentes públicas: capa «Eventos de Inundaciones» de SEGURA EP y
datos/referencia/fuentes_eventos.yaml. Lo nuevo entra como «sin revisar»; lo ya revisado no se
toca salvo que la fuente haya cambiado. Después se ejecuta la verificación automática.

Uso:  uv run python scripts/importar_fuentes_publicas.py
"""

from __future__ import annotations

import sys
from datetime import date

from guayaquil_resiliente.configuracion import (
    REFERENCIA,
    RUTA_ALIAS,
    RUTA_TOPONIMOS,
    RUTA_TOPONIMOS_OSM,
)
from guayaquil_resiliente.ingesta.municipio import CARPETA_MUNICIPIO
from guayaquil_resiliente.ingesta.segura_ep import CAPAS_SEGURA, CARPETA_SEGURA
from guayaquil_resiliente.inventario.almacenamiento import Almacen
from guayaquil_resiliente.inventario.geocodificacion import Geocodificador
from guayaquil_resiliente.inventario.importacion import (
    importar_eventos_segura,
    importar_fuentes_eventos,
)
from guayaquil_resiliente.inventario.revision import evaluar_inventario


def ultimo(patron: str, carpeta) -> object:
    rutas = sorted(carpeta.glob(patron))
    return rutas[-1] if rutas else None


def main() -> int:
    registros = []
    originales = sorted(CARPETA_SEGURA.glob("*/eventos_inundaciones/capa_*.esrijson"))
    if originales:
        ruta = originales[-1]
        capa = CAPAS_SEGURA["eventos_inundaciones"]
        r, avisos = importar_eventos_segura(
            ruta, f"{capa.url_servicio}/{capa.capa_id}", date.fromisoformat(ruta.parts[-3])
        )
        registros += r
        print(f"SEGURA EP «Eventos de Inundaciones»: {len(r)} registros ({len(avisos)} avisos).")
        for a in avisos[:10]:
            print("  ·", a)
    else:
        print(
            "AVISO: falta descargar la capa (scripts/descargar_capas_segura_ep.py).",
            file=sys.stderr,
        )

    geo = Geocodificador.desde_referencia(RUTA_TOPONIMOS, RUTA_TOPONIMOS_OSM, RUTA_ALIAS)
    r, avisos = importar_fuentes_eventos(REFERENCIA / "fuentes_eventos.yaml", geo)
    registros += r
    ubicados = sum(x.geometria is not None for x in r)
    print(f"fuentes_eventos.yaml: {len(r)} registros, {ubicados} con ubicación exacta.")
    for a in avisos:
        print("  ·", a)

    with Almacen() as almacen:
        c = almacen.guardar_importacion(registros)
        print(
            f"Nuevos {c['nuevos']}; sin revisar actualizados {c['actualizados']}; revisados "
            f"conservados {c['revisados_conservados']}; revisados que cambiaron en la fuente "
            f"(vuelven a revisión) {c['cambiados']}. Total: {almacen.contar()}."
        )
        conteo = evaluar_inventario(
            almacen,
            geo,
            ultimo("*/eventos_inundaciones/capa_*.esrijson", CARPETA_SEGURA),
            ultimo("*/capa_09.esrijson", CARPETA_MUNICIPIO),
        )
        print(
            f"Verificación automática: {conteo['alta']} aprobables en bloque, "
            f"{conteo['revisar']} para revisar uno a uno."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
