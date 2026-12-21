"""Constantes y rutas del proyecto (CLAUDE.md §7.1 y §8)."""

from __future__ import annotations

import os
from pathlib import Path
from zoneinfo import ZoneInfo

from guayaquil_resiliente import __version__

RAIZ = Path(__file__).resolve().parents[2]
DATOS = RAIZ / "datos"
ORIGINALES = DATOS / "originales"
PROCESADOS = DATOS / "procesados"
REFERENCIA = DATOS / "referencia"
RUTA_TOPONIMOS = REFERENCIA / "toponimos.yaml"
RUTA_TOPONIMOS_OSM = REFERENCIA / "toponimos_osm.parquet"
RUTA_ALIAS = REFERENCIA / "alias_toponimos.yaml"
RUTA_INVENTARIO = Path(os.environ.get("GR_RUTA_INVENTARIO") or (PROCESADOS / "inventario.duckdb"))

ZONA_HORARIA = ZoneInfo("America/Guayaquil")
EPSG_ANALISIS = 32717  # WGS 84 / UTM zona 17S
EPSG_WEB = 4326

# Caja amplia del cantón Guayaquil en EPSG:32717 (incluye Puná y zonas rurales con margen).
# Sirve para detectar coordenadas absurdas (p. ej., latitud y longitud invertidas).
CAJA_CANTON_32717 = (540_000.0, 9_660_000.0, 720_000.0, 9_840_000.0)

URL_GEOPORTAL = (
    "https://geoportalcat.guayaquil.gob.ec/arcgis/rest/services/"
    "Geoportal_Actualizado/GEOPORTAL_ACTUALIZADO/MapServer"
)

# Identificable, sin datos personales (CLAUDE.md §12.4).
USER_AGENT = f"GuayaquilResiliente/{__version__} (proyecto civico de codigo abierto)"
TIEMPO_ESPERA_S = 30
REINTENTOS_MAXIMOS = 3
