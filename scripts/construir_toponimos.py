"""Construye datos/referencia/toponimos.yaml desde las capas municipales descargadas.

Requiere haber ejecutado antes:
    uv run python scripts/descargar_capas_municipales.py --capas 4 5 9 20 21

Las vías (capas 20 y 21) se guardan con su línea en WKT para poder calcular intersecciones.
Los alias curados a mano viven en datos/referencia/alias_toponimos.yaml y no se sobrescriben.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime

import yaml

from guayaquil_resiliente.configuracion import RUTA_TOPONIMOS, RUTA_TOPONIMOS_OSM, ZONA_HORARIA
from guayaquil_resiliente.esquemas import TipoUbicacion
from guayaquil_resiliente.ingesta import osm
from guayaquil_resiliente.ingesta.municipio import toponimos_desde_originales
from guayaquil_resiliente.inventario.geocodificacion import guardar_toponimos_parquet


def construir_osm() -> None:
    ruta = osm.ultima_descarga()
    if ruta is None:
        print("AVISO: no hay descarga de OSM (ejecute scripts/descargar_osm.py).", file=sys.stderr)
        return
    datos = json.loads(ruta.read_text("utf-8"))
    toponimos = osm.toponimos_desde_overpass(datos, f"osm_{ruta.parent.name}")
    guardar_toponimos_parquet(toponimos, RUTA_TOPONIMOS_OSM)
    print(
        f"{len(toponimos)} topónimos de OSM escritos en {RUTA_TOPONIMOS_OSM} "
        f"({osm.ATRIBUCION_OSM})."
    )


def main() -> int:
    construir_osm()
    toponimos, faltantes = toponimos_desde_originales()
    for capa in faltantes:
        print(
            f"AVISO: falta la descarga de la capa {capa.capa_id} ({capa.nombre}).", file=sys.stderr
        )
    if not toponimos:
        print("No hay capas descargadas: no se genera el diccionario.", file=sys.stderr)
        return 1

    entradas = []
    for t in sorted(toponimos, key=lambda t: (t.tipo_ubicacion.value, t.nombre)):
        e = {
            "nombre": t.nombre,
            "tipo_ubicacion": t.tipo_ubicacion.value,
            "precision_m": t.precision_m,
            "fuente": t.fuente,
        }
        if t.alias:
            e["alias"] = list(t.alias)
        if t.tipo_ubicacion == TipoUbicacion.TRAMO_VIA:
            e["wkt"] = t.geometria.simplify(2.0).wkt
        else:
            e["x"], e["y"] = round(t.geometria.x, 1), round(t.geometria.y, 1)
        entradas.append(e)

    documento = {
        "version": 1,
        "generado": datetime.now(ZONA_HORARIA).isoformat(timespec="seconds"),
        "crs": "EPSG:32717",
        "procedencia": "Geoportal del Municipio de Guayaquil (capas 4, 5, 9, 20, 21). Licencia "
        "no declarada: no redistribuir sin autorización.",
        "nota_precision": "precision_m = radio del círculo mínimo que contiene la geometría.",
        "toponimos": entradas,
    }
    RUTA_TOPONIMOS.parent.mkdir(parents=True, exist_ok=True)
    RUTA_TOPONIMOS.write_text(
        yaml.safe_dump(documento, allow_unicode=True, sort_keys=False, width=1000), "utf-8"
    )
    conteo: dict[str, int] = {}
    for e in entradas:
        conteo[e["tipo_ubicacion"]] = conteo.get(e["tipo_ubicacion"], 0) + 1
    print(f"{len(entradas)} topónimos escritos en {RUTA_TOPONIMOS}: {conteo}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
