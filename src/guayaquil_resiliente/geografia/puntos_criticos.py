"""Puntos críticos: agrupación espacial de registros cercanos (CLAUDE.md §6.2).

Algoritmo tipo DBSCAN con min_samples = 1 (componentes conexas): dos registros quedan en el mismo
punto si distan ≤ `radio_m`. El radio debe ser ≥ la precisión de los registros que se agrupan;
por eso solo se agrupan registros con `precision_m` ≤ `precision_max_m`. Los menos precisos
(sectores, parroquias) quedan como puntos propios marcados como «área», sin fusionarse.

Un «evento» de un punto es una fecha local distinta (varios reportes del mismo día = 1 evento).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from shapely import STRtree
from shapely.geometry import MultiPoint, Point

from guayaquil_resiliente.esquemas import EventoAnegacion

RADIO_M = 250.0
PRECISION_MAX_AGRUPABLE_M = 250


@dataclass
class PuntoCritico:
    id_punto: str
    geometria: Point  # EPSG:32717
    precision_m: int
    registros: list[EventoAnegacion] = field(default_factory=list)
    es_area: bool = False

    @property
    def fechas(self) -> list:
        return sorted({r.fecha_hora_corte.date() for r in self.registros})

    @property
    def n_eventos(self) -> int:
        return len(self.fechas)


def agrupar(
    registros: list[EventoAnegacion],
    radio_m: float = RADIO_M,
    precision_max_m: int = PRECISION_MAX_AGRUPABLE_M,
) -> list[PuntoCritico]:
    ubicados = [r for r in registros if r.geometria is not None]
    agrupables = [r for r in ubicados if r.precision_m <= precision_max_m]
    sueltos = [r for r in ubicados if r.precision_m > precision_max_m]
    if radio_m < max((r.precision_m for r in agrupables), default=0):
        raise ValueError("El radio de agrupación debe ser ≥ la precisión de los registros.")

    geoms = [r.geometria.representative_point() for r in agrupables]
    padre = list(range(len(geoms)))

    def raiz(i: int) -> int:
        while padre[i] != i:
            padre[i] = padre[padre[i]]
            i = padre[i]
        return i

    if geoms:
        arbol = STRtree(geoms)
        for i, g in enumerate(geoms):
            for j in arbol.query(g, predicate="dwithin", distance=radio_m):
                ri, rj = raiz(i), raiz(int(j))
                if ri != rj:
                    padre[ri] = rj
    grupos: dict[int, list[int]] = defaultdict(list)
    for i in range(len(geoms)):
        grupos[raiz(i)].append(i)

    puntos: list[PuntoCritico] = []
    for miembros in grupos.values():
        pts = MultiPoint([geoms[i] for i in miembros])
        centro = pts.centroid
        dispersion = max(centro.distance(geoms[i]) for i in miembros)
        precision = int(max(agrupables[i].precision_m for i in miembros) + dispersion)
        puntos.append(PuntoCritico("", centro, precision, [agrupables[i] for i in miembros]))
    for r in sueltos:
        puntos.append(
            PuntoCritico("", r.geometria.representative_point(), r.precision_m, [r], es_area=True)
        )
    puntos.sort(key=lambda p: (-p.n_eventos, p.geometria.x, p.geometria.y))
    for k, p in enumerate(puntos, start=1):
        p.id_punto = f"P{k:04d}"
    return puntos
