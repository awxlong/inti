"""Capas del geoportal municipal y construcción del diccionario de topónimos (Fase 1)."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from guayaquil_resiliente.configuracion import ORIGINALES
from guayaquil_resiliente.esquemas import TipoUbicacion
from guayaquil_resiliente.ingesta.arcgis_rest import leer_original
from guayaquil_resiliente.inventario.geocodificacion import (
    Toponimo,
    clave,
    precision_de_geometria,
)


@dataclass(frozen=True)
class CapaMunicipal:
    capa_id: int
    nombre: str
    uso: str
    campo_nombre: str | None = None
    tipo_ubicacion: TipoUbicacion | None = None
    campo_alias: str | None = None


# Verificadas con ?f=pjson el 20-dic-2026 (nombres de campos incluidos).
CAPAS: dict[int, CapaMunicipal] = {
    c.capa_id: c
    for c in [
        CapaMunicipal(4, "sectores_nomenclatura", "toponimos", "SECT_NOMEN", TipoUbicacion.SECTOR),
        CapaMunicipal(5, "cooperativas_urbanizaciones", "toponimos", "Coop", TipoUbicacion.SECTOR),
        CapaMunicipal(7, "manzanas", "contexto"),
        CapaMunicipal(8, "escorrentias", "contexto"),
        CapaMunicipal(9, "parroquias_urbanas", "toponimos", "Nam", TipoUbicacion.PARROQUIA),
        CapaMunicipal(14, "estructura_fluvial", "contexto"),
        CapaMunicipal(
            20, "vias_primarias", "toponimos", "DENOMINACI", TipoUbicacion.TRAMO_VIA, "NOMEN_ALFA"
        ),
        CapaMunicipal(
            21, "vias_secundarias", "toponimos", "DENOMINACI", TipoUbicacion.TRAMO_VIA, "NOMEN_ALFA"
        ),
        CapaMunicipal(46, "predios_en_riesgo", "contexto"),
        CapaMunicipal(48, "tuberias_aguas_lluvias", "contexto"),
        CapaMunicipal(55, "rios_y_esteros", "contexto"),
    ]
}
CAPAS_TOPONIMOS = [c for c in CAPAS.values() if c.campo_nombre]
CARPETA_MUNICIPIO = ORIGINALES / "municipio"

# Partes separadas menos de esto se consideran el mismo lugar (p. ej., parroquia en 2 polígonos).
DISTANCIA_FUSION_M = 200.0
_VALORES_VACIOS = {"", "<null>", "null", "none", "s/n", "sin nombre"}


def ultima_descarga(capa_id: int, carpeta: Path = CARPETA_MUNICIPIO) -> Path | None:
    """Ruta del original más reciente de la capa (carpetas fechadas AAAA-MM-DD)."""
    candidatos = sorted(carpeta.glob(f"*/capa_{capa_id:02d}.esrijson"))
    return candidatos[-1] if candidatos else None


def nombre_valido(valor: object) -> str | None:
    if not isinstance(valor, str):
        return None
    limpio = " ".join(valor.split())
    return None if limpio.lower() in _VALORES_VACIOS else limpio


def toponimos_desde_entidades(
    entidades: list[dict], capa: CapaMunicipal, fuente: str
) -> list[Toponimo]:
    """Agrupa entidades por nombre; fusiona partes cercanas y separa homónimos lejanos."""
    grupos: dict[str, list[tuple[str, BaseGeometry]]] = defaultdict(list)
    alias: dict[str, set[str]] = defaultdict(set)
    for e in entidades:
        nombre = nombre_valido(e["atributos"].get(capa.campo_nombre))
        geom = e["geometria"]
        if nombre is None or geom is None or geom.is_empty:
            continue
        if not geom.is_valid:
            geom = geom.buffer(0)
        grupos[clave(nombre)].append((nombre, geom))
        if capa.campo_alias:
            otro = nombre_valido(e["atributos"].get(capa.campo_alias))
            if otro and clave(otro) != clave(nombre):
                alias[clave(nombre)].add(_titulo(otro))

    salida: list[Toponimo] = []
    es_via = capa.tipo_ubicacion == TipoUbicacion.TRAMO_VIA
    for k, miembros in grupos.items():
        nombre = sorted(n for n, _ in miembros)[0]
        for componente in _componentes([g for _, g in miembros]):
            # Las vías conservan su línea (para intersecciones); el resto, un punto.
            geom = componente if es_via else componente.representative_point()
            salida.append(
                Toponimo(
                    nombre=_titulo(nombre),
                    tipo_ubicacion=capa.tipo_ubicacion,
                    geometria=geom,
                    precision_m=precision_de_geometria(componente),
                    fuente=fuente,
                    alias=tuple(sorted(alias.get(k, ()))),
                )
            )
    return salida


def _componentes(geometrias: list[BaseGeometry]) -> list[BaseGeometry]:
    """Une geometrías que distan < DISTANCIA_FUSION_M; devuelve un objeto por componente."""
    restantes = list(geometrias)
    componentes = []
    while restantes:
        grupo = [restantes.pop()]
        cambio = True
        while cambio:
            cambio = False
            for g in list(restantes):
                if any(g.distance(h) < DISTANCIA_FUSION_M for h in grupo):
                    grupo.append(g)
                    restantes.remove(g)
                    cambio = True
        componentes.append(unary_union(grupo))
    return componentes


_MINUSCULAS = {"de", "del", "la", "las", "los", "el", "y", "e"}
_ROMANO = re.compile(r"^(?=[ivxl]+$)(x{0,3})(ix|iv|v?i{0,3})$")


def _titulo(nombre: str) -> str:
    """«SAUCES VI ETAPA» → «Sauces VI Etapa»."""
    salida = []
    for i, p in enumerate(nombre.lower().split()):
        if i > 0 and _ROMANO.match(p):
            salida.append(p.upper())
        elif i > 0 and p in _MINUSCULAS:
            salida.append(p)
        else:
            salida.append(p[:1].upper() + p[1:])
    return " ".join(salida)


def toponimos_desde_originales(carpeta: Path = CARPETA_MUNICIPIO) -> tuple[list[Toponimo], list]:
    """Construye topónimos desde las descargas más recientes. Devuelve (toponimos, faltantes)."""
    toponimos: list[Toponimo] = []
    faltantes = []
    for capa in CAPAS_TOPONIMOS:
        ruta = ultima_descarga(capa.capa_id, carpeta)
        if ruta is None:
            faltantes.append(capa)
            continue
        fuente = f"municipio_capa_{capa.capa_id:02d}_{ruta.parent.name}"
        toponimos.extend(toponimos_desde_entidades(leer_original(ruta), capa, fuente))
    return toponimos, faltantes
