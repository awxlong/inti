"""Guardar y leer registros `evento_anegacion` en DuckDB; exportar a GeoParquet y CSV.

La geometría se guarda como WKB en EPSG:32717. No se usa la extensión `spatial` de DuckDB en
el núcleo para que todo funcione sin descargar extensiones (y sin red en las pruebas).
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

import duckdb
import geopandas as gpd
import pandas as pd
from shapely import wkb

from guayaquil_resiliente.configuracion import EPSG_ANALISIS, EPSG_WEB, RUTA_INVENTARIO
from guayaquil_resiliente.esquemas import EventoAnegacion

TABLA = "evento_anegacion"

_DDL = f"""
CREATE TABLE IF NOT EXISTS {TABLA} (
    id_registro             VARCHAR PRIMARY KEY,
    fecha_hora_corte        TIMESTAMPTZ NOT NULL,
    toponimo_original       VARCHAR NOT NULL,
    tipo_ubicacion          VARCHAR,
    geometria_wkb           BLOB,
    precision_m             INTEGER,
    metodo_geocodificacion  VARCHAR,
    institucion_informante  VARCHAR NOT NULL,
    url_fuente              VARCHAR NOT NULL,
    fecha_consulta          DATE NOT NULL,
    tipo_fuente             VARCHAR NOT NULL,
    profundidad_cm          INTEGER,
    causa_mencionada        VARCHAR,
    revisado_por_persona    BOOLEAN NOT NULL,
    notas                   VARCHAR,
    id_boletin              VARCHAR,
    licencia                VARCHAR,
    calidad                 VARCHAR,
    fecha_ingesta           TIMESTAMPTZ NOT NULL,
    resolucion_temporal     VARCHAR NOT NULL DEFAULT 'hora'
)
"""

# Migraciones para bases creadas con versiones anteriores del esquema.
_MIGRACIONES = [
    f"ALTER TABLE {TABLA} ADD COLUMN IF NOT EXISTS resolucion_temporal VARCHAR DEFAULT 'hora'",
]

_COLUMNAS = [
    "id_registro", "fecha_hora_corte", "toponimo_original", "tipo_ubicacion", "geometria_wkb",
    "precision_m", "metodo_geocodificacion", "institucion_informante", "url_fuente",
    "fecha_consulta", "tipo_fuente", "profundidad_cm", "causa_mencionada",
    "revisado_por_persona", "notas", "id_boletin", "licencia", "calidad", "fecha_ingesta",
    "resolucion_temporal",
]  # fmt: skip

# Columnas que se publican (sin `notas` internas ni metadatos de ingesta).
COLUMNAS_PUBLICAS = [
    "id_registro", "fecha_hora_corte", "toponimo_original", "tipo_ubicacion", "precision_m",
    "metodo_geocodificacion", "institucion_informante", "url_fuente", "fecha_consulta",
    "tipo_fuente", "profundidad_cm", "causa_mencionada", "id_boletin", "licencia",
    "resolucion_temporal",
]  # fmt: skip


class Almacen:
    """Inventario local en DuckDB."""

    def __init__(self, ruta: str | Path = RUTA_INVENTARIO):
        self.ruta = Path(ruta)
        if str(ruta) != ":memory:":
            self.ruta.parent.mkdir(parents=True, exist_ok=True)
        self._con = duckdb.connect(str(ruta))
        self._con.execute("SET TimeZone = 'America/Guayaquil'")
        self._con.execute(_DDL)
        for migracion in _MIGRACIONES:
            self._con.execute(migracion)

    def cerrar(self) -> None:
        self._con.close()

    def __enter__(self) -> Almacen:
        return self

    def __exit__(self, *_: object) -> None:
        self.cerrar()

    # ------------------------------------------------------------------ escritura
    def guardar(self, registros: Iterable[EventoAnegacion]) -> int:
        """Inserta o reemplaza (por `id_registro`). Devuelve cuántos se guardaron."""
        filas = [_a_fila(r) for r in registros]
        if not filas:
            return 0
        marcadores = ", ".join("?" for _ in _COLUMNAS)
        self._con.executemany(
            f"INSERT OR REPLACE INTO {TABLA} ({', '.join(_COLUMNAS)}) VALUES ({marcadores})",
            filas,
        )
        return len(filas)

    def marcar_revisados(self, ids: Iterable[str]) -> int:
        """Marca registros como revisados por una persona. Devuelve cuántos cambiaron."""
        ids = list(ids)
        if not ids:
            return 0
        marcadores = ", ".join("?" for _ in ids)
        antes = self._con.execute(
            f"SELECT count(*) FROM {TABLA} WHERE revisado_por_persona AND id_registro IN "
            f"({marcadores})",
            ids,
        ).fetchone()[0]
        self._con.execute(
            f"UPDATE {TABLA} SET revisado_por_persona = TRUE WHERE id_registro IN ({marcadores})",
            ids,
        )
        despues = self._con.execute(
            f"SELECT count(*) FROM {TABLA} WHERE revisado_por_persona AND id_registro IN "
            f"({marcadores})",
            ids,
        ).fetchone()[0]
        return despues - antes

    # ------------------------------------------------------------------ lectura
    def contar(self) -> int:
        return self._con.execute(f"SELECT count(*) FROM {TABLA}").fetchone()[0]

    def leer(self) -> list[EventoAnegacion]:
        """Lee y revalida todos los registros (si alguno ya no cumple el esquema, falla)."""
        df = self._con.execute(
            f"SELECT {', '.join(_COLUMNAS)} FROM {TABLA} ORDER BY fecha_hora_corte"
        ).df()
        return [_de_fila(fila) for fila in df.to_dict("records")]

    def a_geodataframe(self, solo_publicables: bool = False) -> gpd.GeoDataFrame:
        registros = self.leer()
        if solo_publicables:
            registros = [r for r in registros if r.publicable]
        filas = [r.a_diccionario() for r in registros]
        df = pd.DataFrame(filas, columns=[*_COLUMNAS[:4], "geometria", *_COLUMNAS[5:]])
        return gpd.GeoDataFrame(df, geometry="geometria", crs=f"EPSG:{EPSG_ANALISIS}")

    # ------------------------------------------------------------------ exportación
    def exportar_geoparquet(self, ruta: str | Path, solo_publicables: bool = True) -> Path:
        """GeoParquet en EPSG:32717 (análisis)."""
        ruta = Path(ruta)
        gdf = self.a_geodataframe(solo_publicables)
        if solo_publicables:
            gdf = gdf[[*COLUMNAS_PUBLICAS, "geometria"]]
        ruta.parent.mkdir(parents=True, exist_ok=True)
        gdf.to_parquet(ruta)
        return ruta

    def exportar_csv(self, ruta: str | Path, solo_publicables: bool = True) -> Path:
        """CSV con representante puntual en EPSG:4326 (`longitud`, `latitud`) para la web."""
        ruta = Path(ruta)
        gdf = self.a_geodataframe(solo_publicables)
        puntos = gdf.geometry.representative_point().to_crs(EPSG_WEB)
        df = pd.DataFrame(gdf.drop(columns="geometria"))
        if solo_publicables:
            df = df[COLUMNAS_PUBLICAS]
        df["longitud"] = puntos.x.round(6)
        df["latitud"] = puntos.y.round(6)
        df["fecha_hora_corte"] = df["fecha_hora_corte"].map(_iso)
        ruta.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(ruta, index=False)
        return ruta


def _iso(valor: datetime) -> str:
    return pd.Timestamp(valor).isoformat()


def _a_fila(r: EventoAnegacion) -> list:
    d = r.a_diccionario()
    d["geometria_wkb"] = wkb.dumps(r.geometria) if r.geometria is not None else None
    return [d[c] for c in _COLUMNAS]


def _nulo(valor):
    """Convierte NaN/NaT/NA de pandas en None (los nulos nunca se vuelven 0)."""
    if valor is None:
        return None
    try:
        if pd.isna(valor):
            return None
    except (TypeError, ValueError):
        pass
    return valor


def _de_fila(fila: dict) -> EventoAnegacion:
    f = {k: _nulo(v) for k, v in fila.items()}
    geom = f.pop("geometria_wkb")
    for clave in ("precision_m", "profundidad_cm"):
        if f[clave] is not None:
            f[clave] = int(f[clave])
    for clave in ("fecha_hora_corte", "fecha_ingesta"):
        f[clave] = pd.Timestamp(f[clave]).to_pydatetime()
    f["fecha_consulta"] = pd.Timestamp(f["fecha_consulta"]).date()
    f["revisado_por_persona"] = bool(f["revisado_por_persona"])
    f["geometria"] = wkb.loads(bytes(geom)) if geom is not None else None
    return EventoAnegacion(**f)
