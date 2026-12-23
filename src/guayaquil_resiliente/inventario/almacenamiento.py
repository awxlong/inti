"""Guardar y leer registros `evento_anegacion` en DuckDB; exportar a GeoParquet y CSV.

La geometría se guarda como WKB en EPSG:32717. No se usa la extensión `spatial` de DuckDB en
el núcleo para que todo funcione sin descargar extensiones (y sin red en las pruebas).
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

import duckdb
import geopandas as gpd
import pandas as pd
from shapely import wkb

from guayaquil_resiliente.configuracion import (
    EPSG_ANALISIS,
    EPSG_WEB,
    RUTA_INVENTARIO,
    ZONA_HORARIA,
)
from guayaquil_resiliente.esquemas import EventoAnegacion, MetodoRevision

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
    resolucion_temporal     VARCHAR NOT NULL DEFAULT 'hora',
    metodo_revision         VARCHAR,
    descartado              BOOLEAN NOT NULL DEFAULT FALSE,
    fecha_incierta          BOOLEAN NOT NULL DEFAULT FALSE,
    motivo_descarte         VARCHAR,
    huella_fuente           VARCHAR
)
"""

TABLA_EVALUACION = "revision_automatica"
_DDL_EVALUACION = f"""
CREATE TABLE IF NOT EXISTS {TABLA_EVALUACION} (
    id_registro       VARCHAR PRIMARY KEY,
    confianza         VARCHAR NOT NULL,
    motivos           VARCHAR NOT NULL,
    verificaciones    VARCHAR NOT NULL,
    alternativas      VARCHAR NOT NULL,
    version_reglas    VARCHAR NOT NULL,
    fecha_evaluacion  TIMESTAMPTZ NOT NULL,
    sugerencia        VARCHAR
)
"""
# Campos que decide la persona revisora y que una reimportación no debe pisar.
CAMPOS_REVISION = (
    "revisado_por_persona",
    "metodo_revision",
    "descartado",
    "motivo_descarte",
    "fecha_incierta",
)

# Migraciones para bases creadas con versiones anteriores del esquema.
_MIGRACIONES = [
    f"ALTER TABLE {TABLA} ADD COLUMN IF NOT EXISTS resolucion_temporal VARCHAR DEFAULT 'hora'",
    f"ALTER TABLE {TABLA} ADD COLUMN IF NOT EXISTS metodo_revision VARCHAR",
    f"ALTER TABLE {TABLA} ADD COLUMN IF NOT EXISTS descartado BOOLEAN DEFAULT FALSE",
    f"ALTER TABLE {TABLA} ADD COLUMN IF NOT EXISTS motivo_descarte VARCHAR",
    f"ALTER TABLE {TABLA} ADD COLUMN IF NOT EXISTS huella_fuente VARCHAR",
    f"ALTER TABLE {TABLA} ADD COLUMN IF NOT EXISTS fecha_incierta BOOLEAN DEFAULT FALSE",
]

_COLUMNAS = [
    "id_registro", "fecha_hora_corte", "toponimo_original", "tipo_ubicacion", "geometria_wkb",
    "precision_m", "metodo_geocodificacion", "institucion_informante", "url_fuente",
    "fecha_consulta", "tipo_fuente", "profundidad_cm", "causa_mencionada",
    "revisado_por_persona", "notas", "id_boletin", "licencia", "calidad", "fecha_ingesta",
    "resolucion_temporal", "metodo_revision", "descartado", "motivo_descarte", "huella_fuente",
    "fecha_incierta",
]  # fmt: skip

# Columnas que se publican (sin `notas` internas ni metadatos de ingesta).
COLUMNAS_PUBLICAS = [
    "id_registro", "fecha_hora_corte", "toponimo_original", "tipo_ubicacion", "precision_m",
    "metodo_geocodificacion", "institucion_informante", "url_fuente", "fecha_consulta",
    "tipo_fuente", "profundidad_cm", "causa_mencionada", "id_boletin", "licencia",
    "resolucion_temporal", "metodo_revision", "fecha_incierta",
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
        self._con.execute(_DDL_EVALUACION)
        self._con.execute(
            f"ALTER TABLE {TABLA_EVALUACION} ADD COLUMN IF NOT EXISTS sugerencia VARCHAR"
        )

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

    def guardar_importacion(self, registros: Iterable[EventoAnegacion]) -> dict[str, int]:
        """Guarda registros importados sin pisar el trabajo de revisión.

        - Nuevo, o existente sin revisar → se inserta o reemplaza (no se pierde trabajo humano y
          así se aplican mejoras del procesamiento, p. ej., de la depuración de privacidad).
        - Revisado y la fuente no cambió (`huella_fuente` igual) → se conservan la revisión y
          la ubicación elegidas; solo se actualiza el texto depurado (mejoras de privacidad).
        - Revisado y la fuente cambió → se reemplaza y vuelve a «sin revisar».
        """
        registros = list(registros)
        existentes = {
            f[0]: (f[1], bool(f[2]))
            for f in self._con.execute(
                f"SELECT id_registro, huella_fuente, revisado_por_persona FROM {TABLA}"
            ).fetchall()
        }
        reemplazar, conteo = [], {"nuevos": 0, "actualizados": 0, "cambiados": 0,
                                  "revisados_conservados": 0}  # fmt: skip
        for r in registros:
            if r.id_registro not in existentes:
                conteo["nuevos"] += 1
                reemplazar.append(r)
                continue
            huella, revisado = existentes[r.id_registro]
            if not revisado:
                conteo["actualizados"] += 1
                reemplazar.append(r)
            elif r.huella_fuente is not None and huella == r.huella_fuente:
                conteo["revisados_conservados"] += 1
                self._con.execute(
                    f"UPDATE {TABLA} SET toponimo_original = ? WHERE id_registro = ?",
                    [r.toponimo_original, r.id_registro],
                )
            else:
                conteo["cambiados"] += 1
                reemplazar.append(r)
        self.guardar(reemplazar)
        return conteo

    def marcar_revisados(self, ids: Iterable[str], metodo: str = "individual") -> int:
        """Marca registros como revisados por una persona. Devuelve cuántos cambiaron."""
        ids = list(ids)
        if not ids:
            return 0
        MetodoRevision(metodo)  # valida
        marcadores = ", ".join("?" for _ in ids)
        antes = self._con.execute(
            f"SELECT count(*) FROM {TABLA} WHERE revisado_por_persona AND id_registro IN "
            f"({marcadores})",
            ids,
        ).fetchone()[0]
        self._con.execute(
            f"UPDATE {TABLA} SET revisado_por_persona = TRUE, metodo_revision = ? "
            f"WHERE NOT revisado_por_persona AND id_registro IN ({marcadores})",
            [metodo, *ids],
        )
        despues = self._con.execute(
            f"SELECT count(*) FROM {TABLA} WHERE revisado_por_persona AND id_registro IN "
            f"({marcadores})",
            ids,
        ).fetchone()[0]
        return despues - antes

    def descartar(self, id_registro: str, motivo: str) -> None:
        """Una persona excluye un registro (no se borra: queda con su motivo)."""
        if not motivo.strip():
            raise ValueError("Indique el motivo del descarte.")
        r = self.leer_uno(id_registro)
        r.descartado, r.motivo_descarte = True, motivo.strip()
        r.revisado_por_persona, r.metodo_revision = True, MetodoRevision.INDIVIDUAL
        self.guardar([EventoAnegacion(**r.a_diccionario())])

    def marcar_fecha_incierta(self, id_registro: str, incierta: bool = True) -> None:
        """Decisión humana: la fecha de la fuente no es fiable (se conserva tal cual)."""
        self._con.execute(
            f"UPDATE {TABLA} SET fecha_incierta = ? WHERE id_registro = ?", [incierta, id_registro]
        )

    def corregir_ubicacion(self, id_registro: str, ubicacion: dict | None) -> None:
        """Aplica la ubicación elegida por la persona (o ninguna) y aprueba el registro.

        `ubicacion`: dict con geometria (EPSG:32717), tipo_ubicacion, precision_m y
        metodo_geocodificacion; `None` = aprobar con ubicación desconocida.
        """
        d = self.leer_uno(id_registro).a_diccionario()
        claves = ("geometria", "tipo_ubicacion", "precision_m", "metodo_geocodificacion")
        for k in claves:
            d[k] = ubicacion[k] if ubicacion else None
        d["revisado_por_persona"], d["metodo_revision"] = True, MetodoRevision.INDIVIDUAL
        self.guardar([EventoAnegacion(**d)])  # revalida el esquema

    # ------------------------------------------------------------------ evaluación automática
    def guardar_evaluaciones(self, evaluaciones: Iterable) -> int:
        filas = [
            [e.id_registro, e.confianza, json.dumps(e.motivos, ensure_ascii=False),
             json.dumps(e.verificaciones, ensure_ascii=False),
             json.dumps(e.alternativas, ensure_ascii=False), e.version_reglas,
             datetime.now(ZONA_HORARIA),
             json.dumps(getattr(e, "sugerencia", None), ensure_ascii=False)]
            for e in evaluaciones
        ]  # fmt: skip
        if filas:
            self._con.executemany(
                f"INSERT OR REPLACE INTO {TABLA_EVALUACION} (id_registro, confianza, motivos, "
                "verificaciones, alternativas, version_reglas, fecha_evaluacion, sugerencia) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                filas,
            )
        return len(filas)

    def leer_evaluaciones(self) -> dict[str, dict]:
        filas = self._con.execute(
            f"SELECT id_registro, confianza, motivos, verificaciones, alternativas, "
            f"version_reglas, sugerencia FROM {TABLA_EVALUACION}"
        ).fetchall()
        return {
            f[0]: {"confianza": f[1], "motivos": json.loads(f[2]),
                   "verificaciones": json.loads(f[3]), "alternativas": json.loads(f[4]),
                   "version_reglas": f[5], "sugerencia": json.loads(f[6] or "null")}
            for f in filas
        }  # fmt: skip

    # ------------------------------------------------------------------ lectura
    def leer_uno(self, id_registro: str) -> EventoAnegacion:
        df = self._con.execute(
            f"SELECT {', '.join(_COLUMNAS)} FROM {TABLA} WHERE id_registro = ?", [id_registro]
        ).df()
        if df.empty:
            raise KeyError(f"No existe el registro {id_registro}.")
        return _de_fila(df.to_dict("records")[0])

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
    f["descartado"] = bool(f["descartado"]) if f.get("descartado") is not None else False
    f["fecha_incierta"] = bool(f.get("fecha_incierta") or False)
    f["geometria"] = wkb.loads(bytes(geom)) if geom is not None else None
    return EventoAnegacion(**f)
