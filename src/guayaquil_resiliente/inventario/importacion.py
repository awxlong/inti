"""Importación de fuentes públicas al inventario (siempre como «sin revisar»).

1. `datos/referencia/fuentes_eventos.yaml`: hechos transcritos de notas de prensa que citan a
   instituciones. Cada lugar se geocodifica con el diccionario; lo no resuelto queda desconocido.
2. Capa pública «Eventos de Inundaciones» (SNGR / SEGURA EP): trae coordenadas propias.
   Privacidad (CLAUDE.md §2.8): se borran manzana, solar, villa y casa del texto y el punto se
   generaliza al centro de una celda de 200 m (`precision_m` = 200).

Los identificadores son deterministas (UUID v5) para que reimportar no duplique registros.
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import yaml
from shapely.geometry import Point

from guayaquil_resiliente.configuracion import ZONA_HORARIA
from guayaquil_resiliente.esquemas import (
    CausaMencionada,
    ErrorValidacion,
    EventoAnegacion,
    ResolucionTemporal,
    TipoFuente,
    TipoUbicacion,
)
from guayaquil_resiliente.ingesta.arcgis_rest import leer_original
from guayaquil_resiliente.inventario.geocodificacion import EstadoGeocodificacion, Geocodificador

ESPACIO_NOMBRES = uuid.uuid5(uuid.NAMESPACE_URL, "guayaquil-resiliente/inventario")
CELDA_PRIVACIDAD_M = 200

_CAUSAS_SEGURA = {
    "LLUVIAS": CausaMencionada.LLUVIA,
    "AGUAJE/MAREJADA": CausaMencionada.MAREA,
    "DESBORDAMIENTO DE CUERPOS DE AGUA": CausaMencionada.DESBORDAMIENTO,
}
# Referencias a una vivienda concreta: «MZ. 19 SOLAR 15», «SL 9», «VILLA 3», «CASA 12»…
_REFERENCIA_VIVIENDA = re.compile(
    r"\b(?:MZ|MZN|MANZANA|MANZANAS|SOLAR(?:ES)?|SL|SOL|VILLA|CASA|LOTE\s+N[°º]?|#)\.?\s*"
    r"(?:N[°º.]?\s*)?[\dA-Z]*\d[\dA-Z\-]*(?:\s*(?:Y|AL|-|,)\s*[\dA-Z]*\d[\dA-Z\-]*)*",
    re.IGNORECASE,
)


def _uuid(*partes: object) -> str:
    return str(uuid.uuid5(ESPACIO_NOMBRES, "|".join(str(p) for p in partes)))


def depurar_direccion(texto: str | None) -> str:
    """Quita referencias a viviendas concretas y espacios sobrantes."""
    limpio = _REFERENCIA_VIVIENDA.sub(" ", texto or "")
    limpio = re.sub(r"\s*([,/;])\s*(?=[,/;]|$)", "", limpio)
    limpio = re.sub(r"\s+,", ",", limpio)
    limpio = re.sub(r"\s{2,}", " ", limpio).strip(" ,;/-")
    return limpio


def generalizar(x: float, y: float, celda: int = CELDA_PRIVACIDAD_M) -> Point:
    """Centro de la celda de `celda` m que contiene el punto (EPSG:32717)."""
    return Point((x // celda) * celda + celda / 2, (y // celda) * celda + celda / 2)


# ---------------------------------------------------------------------- fuentes_eventos.yaml
def importar_fuentes_eventos(
    ruta: str | Path, geocodificador: Geocodificador
) -> tuple[list[EventoAnegacion], list[str]]:
    """Devuelve (registros, avisos). Solo se preubica lo que el geocodificador da por exacto."""
    datos = yaml.safe_load(Path(ruta).read_text("utf-8")) or {}
    registros: list[EventoAnegacion] = []
    avisos: list[str] = []
    for fuente in datos.get("fuentes") or []:
        for reporte in fuente.get("reportes") or []:
            if reporte.get("importar", True) is False:
                avisos.append(
                    f"{fuente['id']}: reporte de «{reporte['institucion']}» omitido "
                    "(no cita a una institución)."
                )
                continue
            corte = datetime.fromisoformat(reporte["fecha_hora_corte"])
            id_boletin = _uuid(fuente["id"], reporte["institucion"], reporte["fecha_hora_corte"])
            for lugar in reporte.get("lugares") or []:
                r = geocodificador.geocodificar(lugar)
                ubicacion: dict = {}
                if r.estado == EstadoGeocodificacion.EXACTO:
                    ubicacion = dict(
                        geometria=r.geometria,
                        tipo_ubicacion=r.tipo_ubicacion,
                        precision_m=r.precision_m,
                        metodo_geocodificacion=r.metodo_geocodificacion,
                    )
                else:
                    avisos.append(f"«{lugar}»: {r.estado} — {r.mensaje}")
                sugerencia = None
                if r.estado in (EstadoGeocodificacion.DIFUSO, EstadoGeocodificacion.AMBIGUO):
                    nombres = "; ".join(c.toponimo.nombre for c in r.candidatos[:3])
                    sugerencia = f"Geocodificación {r.estado} (sin aplicar). Candidatos: {nombres}"
                try:
                    registros.append(
                        EventoAnegacion(
                            id_registro=_uuid(id_boletin, lugar),
                            fecha_hora_corte=corte,
                            toponimo_original=lugar,
                            institucion_informante=reporte["institucion"],
                            url_fuente=fuente["url"],
                            fecha_consulta=date.fromisoformat(str(fuente["fecha_consulta"])),
                            tipo_fuente=fuente.get("tipo_fuente", "prensa"),
                            causa_mencionada=reporte.get("causa_mencionada"),
                            resolucion_temporal=reporte.get("resolucion_temporal", "hora"),
                            id_boletin=id_boletin,
                            revisado_por_persona=False,
                            calidad=f"geocodificacion_{r.estado}",
                            notas=sugerencia,
                            **ubicacion,
                        )
                    )
                except ErrorValidacion as error:
                    avisos.append(f"«{lugar}»: no importado — {error}")
    return registros, avisos


# ---------------------------------------------------------------------- capa SEGURA EP
def importar_eventos_segura(
    ruta_original: str | Path, url_capa: str, fecha_consulta: date
) -> tuple[list[EventoAnegacion], list[str]]:
    registros: list[EventoAnegacion] = []
    avisos: list[str] = []
    for entidad in leer_original(Path(ruta_original)):
        a, geom = entidad["atributos"], entidad["geometria"]
        oid = a.get("OBJECTID")
        if a.get("FECHA") is None or geom is None:
            avisos.append(f"OBJECTID {oid}: sin fecha o sin geometría; omitido.")
            continue
        # FECHA viene en milisegundos UTC a las 05:00, es decir, 00:00 en Guayaquil: solo día.
        instante = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(milliseconds=a["FECHA"])
        dia = instante.astimezone(ZONA_HORARIA).date()
        partes = [depurar_direccion(a.get("DIRECCION")), (a.get("PARROQUIA") or "").strip()]
        toponimo = " — parroquia ".join(p for p in partes if p) or "sin dirección"
        try:
            registros.append(
                EventoAnegacion(
                    id_registro=_uuid("segura_eventos_inundaciones", oid, a["FECHA"]),
                    fecha_hora_corte=datetime(dia.year, dia.month, dia.day, tzinfo=ZONA_HORARIA),
                    resolucion_temporal=ResolucionTemporal.DIA,
                    toponimo_original=toponimo,
                    institucion_informante="SNGR / Sala Situacional GGRR - SEGURA EP",
                    url_fuente=f"{url_capa}/query?where=OBJECTID%3D{oid}&outFields=*&f=html",
                    fecha_consulta=fecha_consulta,
                    tipo_fuente=TipoFuente.CAPA_OFICIAL_PUBLICA,
                    tipo_ubicacion=TipoUbicacion.SECTOR,
                    geometria=generalizar(geom.x, geom.y),
                    precision_m=CELDA_PRIVACIDAD_M,
                    metodo_geocodificacion="fuente_oficial_generalizada_200m",
                    causa_mencionada=_CAUSAS_SEGURA.get(
                        (a.get("CAUSA") or "").strip().upper(), CausaMencionada.DESCONOCIDA
                    ),
                    revisado_por_persona=False,
                    licencia="Capa pública de SEGURA EP sin licencia declarada; no redistribuir "
                    "datos crudos sin autorización",
                    calidad="tipo_evento_inundacion",
                )
            )
        except ErrorValidacion as error:
            avisos.append(f"OBJECTID {oid}: {error}")
    return registros, avisos
