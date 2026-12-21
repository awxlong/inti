"""Cliente ArcGIS REST de solo lectura (CLAUDE.md §5.1).

- Lee metadatos del servicio y de cada capa antes de descargar.
- Pagina con `resultOffset`/`resultRecordCount` respetando `maxRecordCount`.
- Pide `outSR=32717` y `f=json` (Esri JSON): `f=geojson` no garantiza respetar `outSR`.
- Guarda el original sin modificar, con hash SHA-256 y un archivo de procedencia.
- Tiempo de espera, reintentos limitados y `User-Agent` identificable.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

import requests
from shapely.geometry import LineString, MultiLineString, MultiPoint, Point, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from guayaquil_resiliente.configuracion import (
    EPSG_ANALISIS,
    REINTENTOS_MAXIMOS,
    TIEMPO_ESPERA_S,
    USER_AGENT,
    ZONA_HORARIA,
)

registro = logging.getLogger(__name__)

LIMITE_PAGINA = 1000
# Campos con nombres de usuario del personal municipal: no se conservan en derivados.
CAMPOS_PERSONALES = {"created_user", "last_edited_user"}


class ErrorArcGIS(RuntimeError):
    """El servicio ArcGIS respondió con un error o con datos inesperados."""


class ErrorTransitorio(ErrorArcGIS):
    """Error que puede resolverse reintentando (red, 5xx, límite de tasa)."""


class Sesion(Protocol):
    def get(self, url: str, params: dict | None = ..., timeout: float = ..., **kw: Any) -> Any: ...


@dataclass
class ResultadoDescarga:
    capa_id: int
    nombre: str
    n_entidades: int
    ruta_datos: Path
    ruta_procedencia: Path
    sha256: str


class ClienteArcGIS:
    def __init__(
        self,
        url_servicio: str,
        sesion: Sesion | None = None,
        tiempo_espera_s: float = TIEMPO_ESPERA_S,
    ):
        self.url_servicio = url_servicio.rstrip("/")
        if sesion is None:
            sesion = requests.Session()
            sesion.headers.update({"User-Agent": USER_AGENT})
        self.sesion = sesion
        self.tiempo_espera_s = tiempo_espera_s

    # ------------------------------------------------------------------ HTTP
    @retry(
        retry=retry_if_exception_type(ErrorTransitorio),
        stop=stop_after_attempt(REINTENTOS_MAXIMOS),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        reraise=True,
    )
    def _pedir(self, url: str, params: dict) -> dict:
        try:
            respuesta = self.sesion.get(url, params=params, timeout=self.tiempo_espera_s)
        except (requests.ConnectionError, requests.Timeout) as error:
            raise ErrorTransitorio(f"Sin respuesta de {url}: {error}") from error
        estado = getattr(respuesta, "status_code", 200)
        if estado == 429 or estado >= 500:
            raise ErrorTransitorio(f"El servidor respondió {estado} en {url}.")
        if estado >= 400:
            raise ErrorArcGIS(f"El servidor respondió {estado} en {url}.")
        try:
            datos = respuesta.json()
        except ValueError as error:
            raise ErrorArcGIS(f"La respuesta de {url} no es JSON válido.") from error
        if isinstance(datos, dict) and "error" in datos:
            e = datos["error"]
            codigo = e.get("code")
            mensaje = f"ArcGIS devolvió el error {codigo} en {url}: {e.get('message')}"
            if isinstance(codigo, int) and codigo >= 500:
                raise ErrorTransitorio(mensaje)
            raise ErrorArcGIS(mensaje)
        return datos

    # ------------------------------------------------------------------ metadatos
    def metadatos_servicio(self) -> dict:
        return self._pedir(self.url_servicio, {"f": "json"})

    def metadatos_capa(self, capa_id: int) -> dict:
        return self._pedir(f"{self.url_servicio}/{capa_id}", {"f": "json"})

    def contar(self, capa_id: int, donde: str = "1=1") -> int:
        datos = self._pedir(
            f"{self.url_servicio}/{capa_id}/query",
            {"where": donde, "returnCountOnly": "true", "f": "json"},
        )
        if "count" not in datos:
            raise ErrorArcGIS(f"La capa {capa_id} no devolvió un conteo.")
        return int(datos["count"])

    # ------------------------------------------------------------------ consulta
    def iterar_paginas(
        self,
        capa_id: int,
        donde: str = "1=1",
        campos: str = "*",
        sr_salida: int = EPSG_ANALISIS,
        metadatos: dict | None = None,
    ) -> Iterator[dict]:
        """Itera las páginas de la consulta (Esri JSON) hasta agotar los resultados."""
        metadatos = metadatos or self.metadatos_capa(capa_id)
        capacidades = metadatos.get("advancedQueryCapabilities") or {}
        if not capacidades.get("supportsPagination", False):
            raise ErrorArcGIS(
                f"La capa {capa_id} no admite paginación; no se implementa la descarga por "
                "lotes de objectIds todavía."
            )
        tamano = min(int(metadatos.get("maxRecordCount") or LIMITE_PAGINA), LIMITE_PAGINA)
        campo_oid = _campo_oid(metadatos)
        desplazamiento = 0
        while True:
            params = {
                "where": donde,
                "outFields": campos,
                "returnGeometry": "true",
                "outSR": sr_salida,
                "resultOffset": desplazamiento,
                "resultRecordCount": tamano,
                "f": "json",
            }
            if campo_oid:
                params["orderByFields"] = campo_oid  # orden estable entre páginas
            pagina = self._pedir(f"{self.url_servicio}/{capa_id}/query", params)
            entidades = pagina.get("features")
            if entidades is None:
                raise ErrorArcGIS(f"La capa {capa_id} devolvió una página sin 'features'.")
            _verificar_sr(pagina, sr_salida, capa_id)
            yield pagina
            desplazamiento += len(entidades)
            if not entidades or not pagina.get("exceededTransferLimit", False):
                break

    def descargar_capa(
        self,
        capa_id: int,
        carpeta_destino: Path,
        donde: str = "1=1",
        ahora: datetime | None = None,
    ) -> ResultadoDescarga:
        """Descarga una capa completa y guarda original + procedencia."""
        ahora = ahora or datetime.now(ZONA_HORARIA)
        metadatos = self.metadatos_capa(capa_id)
        esperado = self.contar(capa_id, donde)
        entidades: list[dict] = []
        primera: dict | None = None
        for pagina in self.iterar_paginas(capa_id, donde=donde, metadatos=metadatos):
            primera = primera or pagina
            entidades.extend(pagina["features"])
        if len(entidades) != esperado:
            raise ErrorArcGIS(
                f"La capa {capa_id} anunció {esperado} entidades pero se recibieron "
                f"{len(entidades)}. No se guarda una descarga incompleta."
            )
        original = {
            "geometryType": (primera or {}).get("geometryType", metadatos.get("geometryType")),
            "spatialReference": (primera or {}).get("spatialReference", {"wkid": EPSG_ANALISIS}),
            "fields": (primera or {}).get("fields", metadatos.get("fields")),
            "features": entidades,
        }
        carpeta_destino.mkdir(parents=True, exist_ok=True)
        nombre_base = f"capa_{capa_id:02d}"
        ruta_datos = carpeta_destino / f"{nombre_base}.esrijson"
        contenido = json.dumps(original, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ruta_datos.write_bytes(contenido)
        sha = hashlib.sha256(contenido).hexdigest()
        procedencia = {
            "fuente": "Municipio de Guayaquil — Geoportal ArcGIS REST",
            "url_servicio": self.url_servicio,
            "capa_id": capa_id,
            "nombre_capa": metadatos.get("name"),
            "consulta": {"where": donde, "outSR": EPSG_ANALISIS, "f": "json"},
            "fecha_descarga": ahora.isoformat(),
            "n_entidades": len(entidades),
            "archivo": ruta_datos.name,
            "sha256": sha,
            "copyrightText": metadatos.get("copyrightText", ""),
            "licencia": "No declarada por la fuente: no redistribuir sin autorización.",
            "metadatos_capa": metadatos,
        }
        ruta_proc = carpeta_destino / f"{nombre_base}.procedencia.json"
        ruta_proc.write_text(json.dumps(procedencia, ensure_ascii=False, indent=2), "utf-8")
        registro.info(
            "Capa %s (%s): %d entidades guardadas.", capa_id, metadatos.get("name"), len(entidades)
        )
        return ResultadoDescarga(
            capa_id, metadatos.get("name", ""), len(entidades), ruta_datos, ruta_proc, sha
        )


# ---------------------------------------------------------------------- utilidades
def _campo_oid(metadatos: dict) -> str | None:
    if metadatos.get("objectIdField"):
        return metadatos["objectIdField"]
    for campo in metadatos.get("fields") or []:
        if campo.get("type") == "esriFieldTypeOID":
            return campo["name"]
    return None


def _verificar_sr(pagina: dict, esperado: int, capa_id: int) -> None:
    sr = pagina.get("spatialReference") or {}
    wkids = {sr.get("wkid"), sr.get("latestWkid")}
    if pagina.get("features") and esperado not in wkids:
        raise ErrorArcGIS(
            f"La capa {capa_id} devolvió la referencia espacial {sr} en vez de EPSG:{esperado}."
        )


def verificar_archivo(ruta_datos: Path, ruta_procedencia: Path) -> bool:
    """Comprueba que el original no fue modificado desde su descarga."""
    esperado = json.loads(ruta_procedencia.read_text("utf-8"))["sha256"]
    return hashlib.sha256(ruta_datos.read_bytes()).hexdigest() == esperado


def esri_a_shapely(geometria: dict | None) -> BaseGeometry | None:
    """Convierte una geometría Esri JSON en shapely (sin cambiar de CRS)."""
    if not geometria:
        return None
    if "x" in geometria and "y" in geometria:
        if geometria["x"] is None or geometria["y"] is None:
            return None
        return Point(geometria["x"], geometria["y"])
    if "points" in geometria:
        return MultiPoint([tuple(p[:2]) for p in geometria["points"]])
    if "paths" in geometria:
        lineas = [LineString([tuple(p[:2]) for p in c]) for c in geometria["paths"] if len(c) >= 2]
        if not lineas:
            return None
        return lineas[0] if len(lineas) == 1 else MultiLineString(lineas)
    if "rings" in geometria:
        return _anillos_a_poligono(geometria["rings"])
    raise ErrorArcGIS(f"Tipo de geometría Esri no reconocido: {sorted(geometria)}")


def _anillos_a_poligono(anillos: list[list[list[float]]]) -> BaseGeometry | None:
    """En Esri JSON los anillos exteriores van en sentido horario y los huecos en antihorario."""
    from shapely.geometry import LinearRing

    exteriores: list[Polygon] = []
    huecos: list[LinearRing] = []
    for coords in anillos:
        puntos = [tuple(p[:2]) for p in coords]
        if len(puntos) < 4:
            continue
        anillo = LinearRing(puntos)
        if anillo.is_ccw:
            huecos.append(anillo)
        else:
            exteriores.append(Polygon(anillo))
    if not exteriores:
        return None
    poligonos = []
    for exterior in exteriores:
        propios = [h for h in huecos if exterior.contains(Polygon(h).representative_point())]
        poligonos.append(Polygon(exterior.exterior, propios))
    resultado = unary_union(poligonos) if len(poligonos) > 1 else poligonos[0]
    if not resultado.is_valid:
        resultado = resultado.buffer(0)
    return resultado


def leer_original(ruta_datos: Path) -> list[dict]:
    """Lee un original Esri JSON y devuelve entidades {atributos, geometria (shapely)}.

    Descarta los campos con nombres de usuario del personal (`CAMPOS_PERSONALES`).
    """
    datos = json.loads(Path(ruta_datos).read_text("utf-8"))
    sr = datos.get("spatialReference") or {}
    if EPSG_ANALISIS not in {sr.get("wkid"), sr.get("latestWkid")}:
        raise ErrorArcGIS(f"{ruta_datos} no está en EPSG:{EPSG_ANALISIS} (encontrado: {sr}).")
    salida = []
    for entidad in datos.get("features", []):
        atributos = {
            k: v for k, v in (entidad.get("attributes") or {}).items() if k not in CAMPOS_PERSONALES
        }
        salida.append(
            {"atributos": atributos, "geometria": esri_a_shapely(entidad.get("geometry"))}
        )
    return salida
