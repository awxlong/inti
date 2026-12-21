"""Reproyección explícita entre EPSG:32717 (análisis) y EPSG:4326 (web). CLAUDE.md §7.1."""

from __future__ import annotations

from functools import cache

import shapely
from pyproj import Transformer
from shapely.geometry.base import BaseGeometry

from guayaquil_resiliente.configuracion import EPSG_ANALISIS, EPSG_WEB


@cache
def _transformador(origen: int, destino: int) -> Transformer:
    # always_xy=True: siempre (x, y) = (longitud, latitud) / (este, norte).
    return Transformer.from_crs(f"EPSG:{origen}", f"EPSG:{destino}", always_xy=True)


def reproyectar(geometria: BaseGeometry, origen: int, destino: int) -> BaseGeometry:
    if origen == destino:
        return geometria
    t = _transformador(origen, destino)
    return shapely.transform(geometria, lambda x, y: t.transform(x, y), interleaved=False)


def a_web(geometria: BaseGeometry) -> BaseGeometry:
    """EPSG:32717 → EPSG:4326 (longitud, latitud)."""
    return reproyectar(geometria, EPSG_ANALISIS, EPSG_WEB)


def a_analisis(geometria: BaseGeometry) -> BaseGeometry:
    """EPSG:4326 (longitud, latitud) → EPSG:32717."""
    return reproyectar(geometria, EPSG_WEB, EPSG_ANALISIS)


def lonlat_a_analisis(longitud: float, latitud: float) -> tuple[float, float]:
    if not (-90 <= latitud <= 90 and -180 <= longitud <= 180):
        raise ValueError("Coordenadas geográficas fuera de rango.")
    return _transformador(EPSG_WEB, EPSG_ANALISIS).transform(longitud, latitud)
