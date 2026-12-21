"""Geocodificación de topónimos guayaquileños contra un diccionario versionado (CLAUDE.md §6.1).

Reglas:
- Sin coincidencia → estado `desconocido` y geometría `None`. Nunca se inventa una ubicación.
- Varias ubicaciones posibles → estado `ambiguo` con candidatos; decide una persona.
- Coincidencia difusa → estado `difuso` con candidatos; requiere confirmación humana.
- Cada resultado lleva `precision_m` y `metodo_geocodificacion` honestos.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

import yaml
from rapidfuzz import fuzz, process
from shapely import minimum_bounding_radius
from shapely.geometry import Point
from shapely.geometry.base import BaseGeometry
from shapely.ops import nearest_points

from guayaquil_resiliente.esquemas import TipoUbicacion

PRECISION_INTERSECCION_M = 50
TOLERANCIA_CRUCE_M = 15  # vías que no se tocan por errores de digitalización
UMBRAL_DIFUSO = 88
MAX_CANDIDATOS = 5

_ABREVIATURAS = {
    "av": "avenida", "avda": "avenida", "avd": "avenida",
    "cdla": "ciudadela", "cda": "ciudadela", "cdl": "ciudadela",
    "coop": "cooperativa", "precoop": "precooperativa",
    "urb": "urbanizacion", "mz": "manzana", "mzn": "manzana",
    "sto": "santo", "sta": "santa", "gral": "general", "dr": "doctor",
    "km": "kilometro", "pto": "puerto", "pje": "pasaje", "psje": "pasaje",
    "blq": "bloque", "etp": "etapa",
}  # fmt: skip
_NUMEROS = {
    "uno": "1", "primero": "1", "primera": "1", "dos": "2", "segunda": "2", "segundo": "2",
    "tres": "3", "tercera": "3", "tercero": "3", "cuatro": "4", "cinco": "5", "seis": "6",
    "siete": "7", "ocho": "8", "nueve": "9", "diez": "10", "once": "11", "doce": "12",
    "trece": "13", "catorce": "14", "quince": "15", "veinte": "20", "veinticuatro": "24",
    "veinticinco": "25", "veintiocho": "28", "treinta": "30",
}  # fmt: skip
_ROMANOS = {
    "ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6", "vii": "7", "viii": "8",
    "ix": "9", "x": "10", "xi": "11", "xii": "12",
}  # fmt: skip
# Prefijos genéricos que no distinguen un lugar de otro.
_GENERICOS = {
    "cooperativa", "precooperativa", "ciudadela", "urbanizacion", "sector", "barrio",
    "parroquia", "de", "la", "el", "los", "las", "del", "etapa",
}  # fmt: skip
_SEPARADOR_INTERSECCION = re.compile(r"\s+(?:y|e|con|&)\s+|\s*/\s*", re.IGNORECASE)


def normalizar(texto: str) -> str:
    """Minúsculas, sin tildes ni signos, abreviaturas expandidas y números en cifras."""
    texto = unicodedata.normalize("NFKD", texto or "")
    texto = "".join(c for c in texto if not unicodedata.combining(c)).lower()
    texto = re.sub(r"\bpre[\s.-]*coop\b\.?", "precoop", texto)
    texto = re.sub(r"[^a-z0-9ñ]+", " ", texto)
    fichas = texto.split()
    salida = []
    for i, ficha in enumerate(fichas):
        ficha = _ABREVIATURAS.get(ficha, ficha)
        ficha = re.sub(r"^(\d+)(?:ra|era|da|do|ta|to|va|vo|na|no|ma|mo|a|o)$", r"\1", ficha)
        ficha = _NUMEROS.get(ficha, ficha)
        if ficha in _ROMANOS and i > 0:  # «Sauces VI» → «sauces 6»; no al inicio
            ficha = _ROMANOS[ficha]
        salida.append(ficha)
    return " ".join(salida)


def clave(texto: str) -> str:
    """Normaliza y quita prefijos genéricos («Coop.», «Cdla.», artículos)."""
    fichas = [f for f in normalizar(texto).split() if f not in _GENERICOS]
    return " ".join(fichas) or normalizar(texto)


class EstadoGeocodificacion(StrEnum):
    EXACTO = "exacto"
    DIFUSO = "difuso"
    AMBIGUO = "ambiguo"
    DESCONOCIDO = "desconocido"


@dataclass(frozen=True)
class Toponimo:
    nombre: str
    tipo_ubicacion: TipoUbicacion
    geometria: BaseGeometry  # punto representativo o línea (vías), EPSG:32717
    precision_m: int
    fuente: str
    alias: tuple[str, ...] = ()
    contexto: str | None = None  # p. ej., parroquia o cuadrante, para desambiguar

    @property
    def nombres(self) -> tuple[str, ...]:
        return (self.nombre, *self.alias)


@dataclass
class Candidato:
    toponimo: Toponimo
    puntaje: float
    geometria: BaseGeometry
    precision_m: int


@dataclass
class ResultadoGeocodificacion:
    toponimo_original: str
    estado: EstadoGeocodificacion
    geometria: BaseGeometry | None = None
    tipo_ubicacion: TipoUbicacion | None = None
    precision_m: int | None = None
    metodo_geocodificacion: str | None = None
    candidatos: list[Candidato] = field(default_factory=list)
    mensaje: str = ""

    @property
    def ubicado(self) -> bool:
        return self.geometria is not None


def precision_de_geometria(geometria: BaseGeometry, minimo: int = 50) -> int:
    """Radio del círculo mínimo que contiene la geometría, redondeado hacia arriba a 50 m."""
    radio = float(minimum_bounding_radius(geometria))
    return max(minimo, int(math.ceil(radio / 50.0) * 50))


def _punto_y_precision(t: Toponimo) -> tuple[BaseGeometry, int]:
    """Las vías se representan por su punto medio; la precisión cubre todo el tramo."""
    g = t.geometria
    if g.geom_type in {"LineString", "MultiLineString"}:
        return g.representative_point(), max(t.precision_m, precision_de_geometria(g))
    return g, t.precision_m


class Geocodificador:
    def __init__(self, toponimos: list[Toponimo], umbral_difuso: int = UMBRAL_DIFUSO):
        self.toponimos = toponimos
        self.umbral_difuso = umbral_difuso
        self._indice: dict[str, list[Toponimo]] = defaultdict(list)
        self._vias: dict[str, list[Toponimo]] = defaultdict(list)
        for t in toponimos:
            for nombre in t.nombres:
                for k in {normalizar(nombre), clave(nombre)}:
                    if t not in self._indice[k]:
                        self._indice[k].append(t)
                    if t.tipo_ubicacion == TipoUbicacion.TRAMO_VIA and t not in self._vias[k]:
                        self._vias[k].append(t)
        self._claves = list(self._indice)

    # ------------------------------------------------------------------ carga
    @classmethod
    def desde_yaml(cls, ruta: str | Path, ruta_alias: str | Path | None = None) -> Geocodificador:
        return cls(cargar_toponimos(ruta, ruta_alias))

    # ------------------------------------------------------------------ API
    def geocodificar(self, texto: str) -> ResultadoGeocodificacion:
        texto = (texto or "").strip()
        if not texto:
            return ResultadoGeocodificacion(
                texto, EstadoGeocodificacion.DESCONOCIDO, mensaje="Texto vacío."
            )
        partes = [p for p in _SEPARADOR_INTERSECCION.split(texto) if p.strip()]
        if len(partes) == 2:
            resultado = self._interseccion(texto, partes[0], partes[1])
            if resultado is not None:
                return resultado
        return self._buscar(texto)

    # ------------------------------------------------------------------ internos
    def _buscar(self, texto: str) -> ResultadoGeocodificacion:
        exactos = self._indice.get(normalizar(texto)) or self._indice.get(clave(texto)) or []
        if len(exactos) == 1:
            t = exactos[0]
            geom, prec = _punto_y_precision(t)
            return ResultadoGeocodificacion(
                texto,
                EstadoGeocodificacion.EXACTO,
                geom,
                t.tipo_ubicacion,
                prec,
                "diccionario",
                [Candidato(t, 100.0, geom, prec)],
                f"Coincidencia exacta con «{t.nombre}» ({t.fuente}).",
            )
        if len(exactos) > 1:
            return ResultadoGeocodificacion(
                texto,
                EstadoGeocodificacion.AMBIGUO,
                candidatos=[Candidato(t, 100.0, *_punto_y_precision(t)) for t in exactos],
                mensaje=f"{len(exactos)} lugares con ese nombre: elija uno o deje desconocido.",
            )
        return self._difuso(texto)

    def _difuso(self, texto: str) -> ResultadoGeocodificacion:
        consulta = clave(texto)
        hallados = process.extract(
            consulta,
            self._claves,
            scorer=fuzz.WRatio,
            limit=MAX_CANDIDATOS * 2,
            score_cutoff=self.umbral_difuso,
        )
        candidatos: list[Candidato] = []
        vistos: set[int] = set()
        for k, puntaje, _ in hallados:
            for t in self._indice[k]:
                if id(t) not in vistos:
                    vistos.add(id(t))
                    candidatos.append(Candidato(t, float(puntaje), *_punto_y_precision(t)))
        candidatos = sorted(candidatos, key=lambda c: -c.puntaje)[:MAX_CANDIDATOS]
        if not candidatos:
            return ResultadoGeocodificacion(
                texto,
                EstadoGeocodificacion.DESCONOCIDO,
                mensaje="Sin coincidencias en el diccionario. Ubicación desconocida.",
            )
        mejor = candidatos[0]
        return ResultadoGeocodificacion(
            texto,
            EstadoGeocodificacion.DIFUSO,
            mejor.geometria,
            mejor.toponimo.tipo_ubicacion,
            mejor.precision_m,
            "diccionario_difuso",
            candidatos,
            f"Coincidencia aproximada ({mejor.puntaje:.0f}/100) con «{mejor.toponimo.nombre}». "
            "Confirme antes de guardar.",
        )

    def _buscar_via(self, texto: str) -> tuple[list[Toponimo], bool]:
        """Devuelve (vías, exacta). Parcial: todas las palabras de la consulta están en el nombre
        oficial (p. ej., «Benjamín Rosales» → «Benjamín Rosales Aspiazu»); exige ≥ 2 palabras."""
        exactas = self._vias.get(normalizar(texto)) or self._vias.get(clave(texto))
        if exactas:
            return exactas, True
        fichas = set(clave(texto).split()) - {"avenida", "calle"}
        if len(fichas) < 2:
            return [], False
        parciales: list[Toponimo] = []
        for k, vias in self._vias.items():
            if fichas <= set(k.split()):
                parciales.extend(v for v in vias if v not in parciales)
        return parciales, False

    def _interseccion(self, texto: str, a: str, b: str) -> ResultadoGeocodificacion | None:
        (vias_a, exacta_a), (vias_b, exacta_b) = self._buscar_via(a), self._buscar_via(b)
        if not vias_a or not vias_b:
            return None
        exacta = exacta_a and exacta_b
        puntos = []
        for va in vias_a:
            for vb in vias_b:
                cruce = va.geometria.intersection(vb.geometria)
                if not cruce.is_empty:
                    puntos.append((va, vb, cruce.centroid))
                elif va.geometria.distance(vb.geometria) <= TOLERANCIA_CRUCE_M:
                    # Cruce en «T» digitalizado corto: punto medio entre los más cercanos.
                    p1, p2 = nearest_points(va.geometria, vb.geometria)
                    puntos.append((va, vb, Point((p1.x + p2.x) / 2, (p1.y + p2.y) / 2)))
        if not puntos:
            return ResultadoGeocodificacion(
                texto,
                EstadoGeocodificacion.DESCONOCIDO,
                mensaje=f"Las vías «{a}» y «{b}» existen pero no se cruzan en el diccionario.",
            )

        def candidato(va: Toponimo, vb: Toponimo, p: Point) -> Candidato:
            nombre = f"{va.nombre} y {vb.nombre}"
            t = Toponimo(nombre, TipoUbicacion.INTERSECCION, p, PRECISION_INTERSECCION_M, va.fuente)
            return Candidato(t, 100.0 if exacta else 90.0, p, PRECISION_INTERSECCION_M)

        # Si los cruces están dispersos (> 2 × precisión), es ambiguo.
        centro = puntos[0][2]
        if any(p[2].distance(centro) > 2 * PRECISION_INTERSECCION_M for p in puntos[1:]):
            return ResultadoGeocodificacion(
                texto,
                EstadoGeocodificacion.AMBIGUO,
                candidatos=[candidato(*p) for p in puntos],
                mensaje="Las vías se cruzan en varios lugares: elija uno.",
            )
        va, vb, p = puntos[0]
        if exacta:
            estado, metodo = EstadoGeocodificacion.EXACTO, "diccionario_interseccion"
            mensaje = f"Intersección de «{va.nombre}» y «{vb.nombre}»."
        else:
            estado, metodo = EstadoGeocodificacion.DIFUSO, "diccionario_interseccion_parcial"
            mensaje = (
                f"Intersección aproximada: «{va.nombre}» y «{vb.nombre}» (nombres completados). "
                "Confirme antes de guardar."
            )
        return ResultadoGeocodificacion(
            texto,
            estado,
            Point(p.x, p.y),
            TipoUbicacion.INTERSECCION,
            PRECISION_INTERSECCION_M,
            metodo,
            [candidato(va, vb, p)],
            mensaje,
        )


# ---------------------------------------------------------------------- YAML
def cargar_toponimos(ruta: str | Path, ruta_alias: str | Path | None = None) -> list[Toponimo]:
    """Lee `toponimos.yaml` y, si existe, el archivo de alias curados a mano."""
    from shapely import wkt

    datos = yaml.safe_load(Path(ruta).read_text("utf-8")) or {}
    alias_extra: dict[str, list[str]] = {}
    if ruta_alias and Path(ruta_alias).exists():
        crudo = yaml.safe_load(Path(ruta_alias).read_text("utf-8")) or {}
        for nombre, lista in (crudo.get("alias") or {}).items():
            alias_extra.setdefault(clave(nombre), []).extend(lista or [])
    salida = []
    for e in datos.get("toponimos") or []:
        geom = wkt.loads(e["wkt"]) if "wkt" in e else Point(float(e["x"]), float(e["y"]))
        alias = tuple(e.get("alias") or ()) + tuple(alias_extra.get(clave(e["nombre"]), ()))
        salida.append(
            Toponimo(
                nombre=e["nombre"],
                tipo_ubicacion=TipoUbicacion(e["tipo_ubicacion"]),
                geometria=geom,
                precision_m=int(e["precision_m"]),
                fuente=e.get("fuente", "desconocida"),
                alias=alias,
                contexto=e.get("contexto"),
            )
        )
    return salida
