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
RUTA_AUTORIZACIONES = REFERENCIA / "autorizaciones_redistribucion.yaml"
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


def tipos_fuente_autorizados(ruta: Path | None = None) -> frozenset[str]:
    """Tipos de fuente con autorización escrita para redistribuir (CLAUDE.md §11).

    Solo cuentan las entradas con `tipo_fuente` y `documento` (referencia a la autorización).
    """
    import yaml

    ruta = ruta or RUTA_AUTORIZACIONES
    if not ruta.exists():
        return frozenset()
    entradas = (yaml.safe_load(ruta.read_text("utf-8")) or {}).get("autorizaciones") or []
    return frozenset(
        str(e["tipo_fuente"])
        for e in entradas
        if isinstance(e, dict) and e.get("tipo_fuente") and str(e.get("documento") or "").strip()
    )
