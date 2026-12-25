"""Contraste entre los reportes fechados y los mapas públicos de vulnerabilidad de SEGURA EP.

Pregunta: ¿hay lugares con anegación reportada una y otra vez que **ninguna** capa pública de
vulnerabilidad marca (vías inundables, señalética de amenaza, sitios vulnerables por marea alta,
puntos vulnerables por basura)? Y, si los hay, ¿los habría puesto el pronóstico del proyecto en
su lista de zonas a vigilar **antes** de que ocurrieran (validación temporal estricta)?

Límites que se deben repetir junto a cualquier resultado:

- Que una capa no marque un lugar no significa que SEGURA EP lo desconozca: los reportes salen de
  su propia capa de eventos. Lo que se muestra es que el mapa estático y el registro fechado no
  están unidos.
- Solo se comparan lugares dentro del área que cubre hoy el mapa (envolvente de sus marcas).
- No se compara con Amaru ni con Google Flood Hub: no hay archivo público de lo que mostraron en
  cada fecha.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
from shapely.geometry.base import BaseGeometry
from shapely.strtree import STRtree

from guayaquil_resiliente.analisis import pronostico as pr
from guayaquil_resiliente.analisis import validacion as val
from guayaquil_resiliente.configuracion import PROCESADOS
from guayaquil_resiliente.esquemas import EventoAnegacion
from guayaquil_resiliente.geografia.reproyeccion import a_web
from guayaquil_resiliente.ingesta.arcgis_rest import leer_original
from guayaquil_resiliente.ingesta.segura_ep import CARPETA_SEGURA

# Capas públicas de SEGURA EP que marcan lugares vulnerables a anegación.
CAPAS_MARCAS = (
    "vias_inundables",
    "senaletica_amenaza_inundacion",
    "sitios_vulnerables_marea_alta",
    "puntos_vulnerables_basura_2025",
)
# Un registro queda «fuera del mapa» si la marca oficial más cercana está a más de su precisión
# más este margen. Con la precisión típica de 200 m, eso son 700 m.
MARGEN_M = 500
RUTA_CONTRASTE = PROCESADOS / "contraste_mapas.json"


# Año de cada marca: «anio» en vías inundables (puede ser «2021-2023-2024-2025»: se toma el
# primero); el nombre de la capa de basura dice 2025; señalética y marea alta no declaran fecha.
ANIO_POR_CAPA = {"puntos_vulnerables_basura_2025": 2025}


def anio_de_marca(capa: str, atributos: dict) -> int | None:
    if capa in ANIO_POR_CAPA:
        return ANIO_POR_CAPA[capa]
    valor = str(atributos.get("anio") or "")
    anios = [int(t) for t in valor.replace("-", " ").split() if t.isdigit() and len(t) == 4]
    return min(anios) if anios else None


@dataclass
class MarcasOficiales:
    geometrias: list[BaseGeometry]
    por_capa: dict[str, int]
    faltantes: list[str]
    anios: list[int | None] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.anios:
            self.anios = [None] * len(self.geometrias)
        self._arbol = STRtree(self.geometrias) if self.geometrias else None

    def hasta(self, anio: int) -> MarcasOficiales:
        """El mapa como estaba al final de `anio`. Las marcas sin fecha se conservan: es lo
        prudente, porque hace más difícil que un lugar quede «fuera del mapa»."""
        sel = [i for i, a in enumerate(self.anios) if a is None or a <= anio]
        return MarcasOficiales(
            [self.geometrias[i] for i in sel], dict(self.por_capa), list(self.faltantes),
            [self.anios[i] for i in sel],
        )  # fmt: skip

    def cobertura(self) -> BaseGeometry | None:
        """Área que cubre el mapa: envolvente convexa de todas sus marcas."""
        if not self.geometrias:
            return None
        from shapely.geometry import MultiPoint

        puntos = [c for g in self.geometrias for c in _coordenadas(g)]
        return MultiPoint(puntos).convex_hull

    def distancia(self, geometria: BaseGeometry) -> float | None:
        """Distancia en metros (EPSG:32717) a la marca más cercana; None si no hay marcas."""
        if self._arbol is None:
            return None
        return float(self.geometrias[self._arbol.nearest(geometria)].distance(geometria))

    def anio_mas_antiguo_cerca(self, geometria: BaseGeometry, radio_m: float) -> int | None:
        """Año más antiguo entre las marcas fechadas a menos de `radio_m`."""
        if self._arbol is None:
            return None
        anios = [
            self.anios[i]
            for i in self._arbol.query(geometria.buffer(radio_m))
            if self.anios[i] is not None and self.geometrias[i].distance(geometria) <= radio_m
        ]
        return min(anios) if anios else None


def _coordenadas(g: BaseGeometry) -> list[tuple[float, float]]:
    if hasattr(g, "geoms"):
        return [c for parte in g.geoms for c in _coordenadas(parte)]
    if g.geom_type == "Polygon":
        return list(g.exterior.coords)
    return list(g.coords)


def ultima_capa_segura(nombre: str, carpeta: Path = CARPETA_SEGURA) -> Path | None:
    candidatos = sorted(carpeta.glob(f"*/{nombre}/capa_*.esrijson"))
    return candidatos[-1] if candidatos else None


def cargar_marcas(carpeta: Path = CARPETA_SEGURA) -> MarcasOficiales:
    geometrias, anios, por_capa, faltantes = [], [], {}, []
    for nombre in CAPAS_MARCAS:
        ruta = ultima_capa_segura(nombre, carpeta)
        if ruta is None:
            faltantes.append(nombre)
            continue
        n = 0
        for e in leer_original(ruta):
            if e["geometria"] is None:
                continue
            geometrias.append(e["geometria"])
            anios.append(anio_de_marca(nombre, e["atributos"]))
            n += 1
        por_capa[nombre] = n
    return MarcasOficiales(geometrias, por_capa, faltantes, anios)


def zonas_frente_al_mapa(
    registros: list[EventoAnegacion],
    marcas: MarcasOficiales,
    cobertura: BaseGeometry | None = None,
    margen_m: float = MARGEN_M,
    anio_mapa: int | None = None,
) -> pd.DataFrame:
    """Una fila por zona de 1 km (las mismas del pronóstico) frente al mapa oficial.

    Solo se comparan zonas dentro de `cobertura` (por defecto, el área que cubre hoy el mapa
    vigente): fuera de ella el mapa no dice nada, ni sí ni no.

    - `fuera_de_mapa`: la zona está en la cobertura y **todos** sus registros quedan a más de
      su precisión + `margen_m` de cualquier marca del mapa **como estaba al final de
      `anio_mapa`** (o del mapa vigente si `anio_mapa` es None).
    - `fuera_mapa_vigente`: lo mismo con el mapa vigente.
    - `anio_incorporacion`: si estaba fuera en `anio_mapa` pero hoy hay una marca fechada cerca,
      el año más antiguo de esa marca (el mapa la añadió después).
    """
    mapa = marcas.hasta(anio_mapa) if anio_mapa is not None else marcas
    if cobertura is None:
        cobertura = marcas.cobertura()
    filas = []
    for r in registros:
        if r.descartado or r.fecha_incierta or r.geometria is None:
            continue
        if (r.precision_m or 10**9) > pr.PRECISION_MAXIMA_M:
            continue
        p = r.geometria.representative_point()
        radio = (r.precision_m or 0) + margen_m
        d, d_vig = mapa.distancia(p), marcas.distancia(p)
        filas.append(
            {
                "zona": f"{int(p.x // pr.TAMANO_ZONA_M)}_{int(p.y // pr.TAMANO_ZONA_M)}",
                "x": p.x,
                "y": p.y,
                "dia": r.fecha_hora_corte.date(),
                "lugar": r.toponimo_original,
                "dist_m": d,
                "lejos": d is not None and d > radio,
                "lejos_vigente": d_vig is not None and d_vig > radio,
                "anio_cerca": marcas.anio_mas_antiguo_cerca(p, radio),
            }
        )
    columnas = [
        "zona", "nombre", "lon", "lat", "n_dias", "primer_reporte", "dist_min_m", "en_cobertura",
        "fuera_de_mapa", "fuera_mapa_vigente", "anio_incorporacion",
    ]  # fmt: skip
    if not filas:
        return pd.DataFrame(columns=columnas)
    df = pd.DataFrame(filas)
    salida = []
    for zona, g in df.groupby("zona"):
        centro = pr._punto(g.x.mean(), g.y.mean())
        w = a_web(centro)
        # La zona (1 km) se compara si su centro está en la cobertura del mapa.
        en_cob = bool(cobertura is not None and cobertura.contains(centro))
        fuera = en_cob and bool(g.lejos.all())
        fuera_vig = en_cob and bool(g.lejos_vigente.all())
        anios = [a for a in g.anio_cerca if a is not None and not pd.isna(a)]
        salida.append(
            {
                "zona": zona,
                "nombre": Counter(pr._corto(t) for t in g.lugar).most_common(1)[0][0],
                "lon": w.x,
                "lat": w.y,
                "n_dias": int(g.dia.nunique()),
                "primer_reporte": str(g.dia.min()),
                "dist_min_m": None if g.dist_m.isna().all() else float(g.dist_m.min()),
                "en_cobertura": en_cob,
                "fuera_de_mapa": fuera,
                "fuera_mapa_vigente": fuera_vig,
                "anio_incorporacion": (
                    int(min(anios)) if fuera and not fuera_vig and anios else None
                ),
            }
        )
    return pd.DataFrame(salida, columns=columnas)


def casos_fuera_de_muestra(
    tabla: pd.DataFrame,
    zonas_mapa: pd.DataFrame,
    corte: date = pr.CORTE_POR_DEFECTO,
    k: int = 10,
) -> dict:
    """Ajusta el modelo completo con días ≤ corte y, en los días posteriores con reportes, mira
    en qué puesto de la lista diaria quedó cada zona reportada y si estaba fuera del mapa."""
    corte64 = np.datetime64(corte, "D")
    ajuste, prueba = tabla[tabla.dia <= corte64], tabla[tabla.dia > corte64].copy()
    if ajuste.y.sum() < 10 or prueba.y.sum() < 10:
        return {"suficiente": False, "corte": corte.isoformat(), "k": k}
    variables = pr.VARIANTES["completo"]
    modelo = pr._ajustar(ajuste, variables)
    prueba["p"] = modelo.predict_proba(prueba[variables].to_numpy())[:, 1]
    # Puesto dentro del día; empates resueltos por zona, igual que en exhaustividad@k.
    prueba = prueba.sort_values(["dia", "p", "zona"], ascending=[True, False, True])
    prueba["puesto"] = prueba.groupby("dia").cumcount() + 1
    pos = prueba[prueba.y == 1].merge(
        zonas_mapa[["zona", "nombre", "dist_min_m", "fuera_de_mapa", "lon", "lat",
                    "anio_incorporacion", "primer_reporte"]],
        on="zona", how="left",
    )  # fmt: skip
    pos["fuera_de_mapa"] = pos.fuera_de_mapa.fillna(False).astype(bool)
    en_top = pos[pos.puesto <= k]
    casos = []
    for zona, g in pos[pos.fuera_de_mapa].groupby("zona"):
        aciertos = g[g.puesto <= k]
        if aciertos.empty:
            continue
        casos.append(
            {
                "zona": zona,
                "nombre": g.nombre.iloc[0],
                "lon": float(g.lon.iloc[0]),
                "lat": float(g.lat.iloc[0]),
                "dist_min_m": float(g.dist_min_m.iloc[0]),
                "dias_reportados": int(len(g)),
                "dias_en_top_k": int(len(aciertos)),
                "mejor_puesto": int(g.puesto.min()),
                "dias_antes_del_corte": int(
                    round(np.expm1(g.sort_values("dia").historial.iloc[0]))
                ),
                "primer_reporte": g.primer_reporte.iloc[0],
                "anio_incorporacion": (
                    None
                    if pd.isna(g.anio_incorporacion.iloc[0])
                    else int(g.anio_incorporacion.iloc[0])
                ),
                "detalle": [
                    {
                        "dia": str(pd.Timestamp(f.dia).date()),
                        "lluvia_imerg_mm": round(float(f.lluvia_mm), 1),
                        "pleamar_m": round(float(f.pleamar_m), 2),
                        "puesto": int(f.puesto),
                    }
                    for f in g.sort_values("dia").itertuples()
                ],
            }
        )
    casos.sort(key=lambda c: (-c["dias_en_top_k"], c["mejor_puesto"]))
    return {
        "suficiente": True,
        "corte": corte.isoformat(),
        "k": k,
        "zonas_por_dia": int(prueba.groupby("dia").size().max()),
        "reportes_evaluacion": int(len(pos)),
        "reportes_fuera_de_mapa": int(pos.fuera_de_mapa.sum()),
        "en_top_k": int(len(en_top)),
        "en_top_k_fuera_de_mapa": int(en_top.fuera_de_mapa.sum()),
        # Exhaustividad@k por separado: reportes fuera y dentro del mapa del año de corte.
        "exhaustividad_fuera": _proporcion(
            int(en_top.fuera_de_mapa.sum()), int(pos.fuera_de_mapa.sum())
        ),
        "exhaustividad_dentro": _proporcion(
            int((~en_top.fuera_de_mapa).sum()), int((~pos.fuera_de_mapa).sum())
        ),
        "casos": casos,
    }


def _proporcion(a: int, b: int) -> dict:
    inf, sup = val.wilson(a, b) if b else (None, None)
    return {"a": a, "b": b, "ic_inf": inf, "ic_sup": sup}


def resumen_mapa(zonas_mapa: pd.DataFrame) -> dict:
    urb = zonas_mapa[zonas_mapa.en_cobertura]
    fuera = urb[urb.fuera_de_mapa]
    fuera_vig = urb[urb.fuera_mapa_vigente]
    return {
        "zonas_en_cobertura": int(len(urb)),
        "zonas_fuera_de_mapa": int(len(fuera)),
        "zonas_fuera_con_3_o_mas_dias": int((fuera.n_dias >= 3).sum()),
        "zonas_fuera_mapa_vigente": int(len(fuera_vig)),
        "zonas_incorporadas_despues": int(fuera.anio_incorporacion.notna().sum()),
    }
