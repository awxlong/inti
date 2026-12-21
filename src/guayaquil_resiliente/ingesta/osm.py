"""Calles y lugares con nombre de OpenStreetMap para el geocodificador (CLAUDE.md §5.7).

Se hace UNA consulta a la API Overpass acotada a la zona urbana del cantón Guayaquil (excluye
Durán, al este del río Babahoyo/Guayas). Datos © colaboradores de OpenStreetMap, licencia ODbL.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import requests
from shapely.geometry import LineString, Point

from guayaquil_resiliente.configuracion import ORIGINALES, USER_AGENT, ZONA_HORARIA
from guayaquil_resiliente.esquemas import TipoUbicacion
from guayaquil_resiliente.geografia.reproyeccion import a_analisis
from guayaquil_resiliente.inventario.geocodificacion import (
    Toponimo,
    clave,
    precision_de_geometria,
)

URL_OVERPASS = "https://overpass-api.de/api/interpreter"
# (sur, oeste, norte, este) en grados
CAJA_GUAYAQUIL = (-2.33, -80.10, -1.97, -79.855)
CARPETA_OSM = ORIGINALES / "osm"
ATRIBUCION_OSM = "© colaboradores de OpenStreetMap (ODbL)"
# Nodo de lugar sin polígono: se desconoce su extensión; supuesto conservador.
PRECISION_NODO_LUGAR_M = 750
DISTANCIA_FUSION_VIA_M = 60.0
_CLASES_LUGAR = "neighbourhood|suburb|quarter|hamlet|village|locality|isolated_dwelling"
_ETIQUETAS_ALIAS = ("alt_name", "old_name", "official_name", "short_name", "loc_name")


def consulta_overpass(caja: tuple[float, float, float, float] = CAJA_GUAYAQUIL) -> str:
    s, o, n, e = caja
    b = f"({s},{o},{n},{e})"
    return (
        "[out:json][timeout:180];("
        f'way["highway"]["name"]{b};'
        f'node["place"~"{_CLASES_LUGAR}"]["name"]{b};'
        ");out tags geom;"
    )


def descargar(carpeta: Path = CARPETA_OSM, tiempo_espera_s: int = 240) -> Path:
    respuesta = requests.post(
        URL_OVERPASS,
        data={"data": consulta_overpass()},
        headers={"User-Agent": USER_AGENT},
        timeout=tiempo_espera_s,
    )
    if respuesta.status_code != 200:
        raise RuntimeError(f"Overpass respondió {respuesta.status_code}: {respuesta.text[:200]}")
    contenido = respuesta.content
    ahora = datetime.now(ZONA_HORARIA)
    destino = carpeta / ahora.date().isoformat()
    destino.mkdir(parents=True, exist_ok=True)
    ruta = destino / "overpass_guayaquil.json"
    ruta.write_bytes(contenido)
    datos = json.loads(contenido)
    (destino / "overpass_guayaquil.procedencia.json").write_text(
        json.dumps(
            {
                "fuente": "OpenStreetMap vía API Overpass",
                "url": URL_OVERPASS,
                "consulta": consulta_overpass(),
                "fecha_descarga": ahora.isoformat(timespec="seconds"),
                "fecha_datos_osm": datos.get("osm3s", {}).get("timestamp_osm_base"),
                "sha256": hashlib.sha256(contenido).hexdigest(),
                "n_elementos": len(datos["elements"]),
                "licencia": "ODbL 1.0",
                "atribucion": ATRIBUCION_OSM,
            },
            ensure_ascii=False,
            indent=2,
        ),
        "utf-8",
    )
    return ruta


def ultima_descarga(carpeta: Path = CARPETA_OSM) -> Path | None:
    rutas = sorted(carpeta.glob("*/overpass_guayaquil.json"))
    return rutas[-1] if rutas else None


def toponimos_desde_overpass(datos: dict, fuente: str) -> list[Toponimo]:
    """Une los tramos de una misma calle (por nombre y cercanía) y crea un topónimo por tramo
    continuo; los nodos de lugar se vuelven sectores con precisión conservadora."""
    vias: dict[str, list[tuple[str, LineString, set[str]]]] = defaultdict(list)
    lugares: list[Toponimo] = []
    for el in datos.get("elements", []):
        etiquetas = el.get("tags") or {}
        nombre = (etiquetas.get("name") or "").strip()
        if not nombre:
            continue
        alias = {etiquetas[k].strip() for k in _ETIQUETAS_ALIAS if etiquetas.get(k)}
        if el["type"] == "way" and len(el.get("geometry") or []) >= 2:
            linea = a_analisis(LineString([(p["lon"], p["lat"]) for p in el["geometry"]]))
            vias[clave(nombre)].append((nombre, linea, alias))
        elif el["type"] == "node":
            lugares.append(
                Toponimo(
                    nombre=nombre,
                    tipo_ubicacion=TipoUbicacion.SECTOR,
                    geometria=a_analisis(Point(el["lon"], el["lat"])),
                    precision_m=PRECISION_NODO_LUGAR_M,
                    fuente=fuente,
                    alias=tuple(sorted(alias)),
                    contexto=f"place={etiquetas.get('place')}",
                )
            )
    salida = list(lugares)
    for miembros in vias.values():
        nombre = sorted(m[0] for m in miembros)[0]
        alias = set().union(*(m[2] for m in miembros)) - {nombre}
        for componente in _componentes_lineales([m[1] for m in miembros]):
            salida.append(
                Toponimo(
                    nombre=nombre,
                    tipo_ubicacion=TipoUbicacion.TRAMO_VIA,
                    geometria=componente,
                    precision_m=precision_de_geometria(componente),
                    fuente=fuente,
                    alias=tuple(sorted(alias)),
                )
            )
    return salida


def _componentes_lineales(lineas: list[LineString]):
    """Agrupa líneas a menos de DISTANCIA_FUSION_VIA_M (unión de conjuntos con STRtree)."""
    from shapely import STRtree
    from shapely.ops import linemerge, unary_union

    padre = list(range(len(lineas)))

    def raiz(i: int) -> int:
        while padre[i] != i:
            padre[i] = padre[padre[i]]
            i = padre[i]
        return i

    arbol = STRtree(lineas)
    for i, linea in enumerate(lineas):
        for j in arbol.query(linea, predicate="dwithin", distance=DISTANCIA_FUSION_VIA_M):
            ri, rj = raiz(i), raiz(int(j))
            if ri != rj:
                padre[ri] = rj
    grupos: dict[int, list[LineString]] = defaultdict(list)
    for i, linea in enumerate(lineas):
        grupos[raiz(i)].append(linea)
    for grupo in grupos.values():
        unido = unary_union(grupo)
        yield linemerge(unido) if unido.geom_type == "MultiLineString" else unido
