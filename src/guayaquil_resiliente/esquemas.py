"""Esquema `evento_anegacion` y sus validaciones (CLAUDE.md §7.2).

Principios que se hacen cumplir aquí:
- Toda marca de tiempo lleva zona horaria; se normaliza a America/Guayaquil.
- Los datos faltantes son `None`, nunca `0`.
- La geometría está en EPSG:32717 y dentro del cantón.
- Un registro solo es publicable si una persona lo revisó, tiene ubicación y su fuente permite
  redistribuirlo (las capas y registros oficiales exigen autorización escrita, CLAUDE.md §11).
- Ningún campo de texto libre puede contener datos personales evidentes.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from enum import StrEnum

from shapely.geometry.base import BaseGeometry

from guayaquil_resiliente.configuracion import CAJA_CANTON_32717, ZONA_HORARIA


class ErrorValidacion(ValueError):
    """Un registro no cumple el esquema `evento_anegacion`."""


class TipoUbicacion(StrEnum):
    INTERSECCION = "interseccion"
    TRAMO_VIA = "tramo_via"
    MANZANA = "manzana"
    SECTOR = "sector"
    PARROQUIA = "parroquia"


class CausaMencionada(StrEnum):
    LLUVIA = "lluvia"
    MAREA = "marea"
    SUMIDERO_OBSTRUIDO = "sumidero_obstruido"
    DESBORDAMIENTO = "desbordamiento"
    DESCONOCIDA = "desconocida"


class TipoFuente(StrEnum):
    """Orden de preferencia de fuentes del inventario (CLAUDE.md §4, Fase 0)."""

    REGISTRO_OFICIAL = "registro_oficial"  # entregado formalmente (LOTAIP)
    BOLETIN_OFICIAL = "boletin_oficial"  # publicación pública de la institución
    PRENSA = "prensa"  # nota de prensa que cita a una institución
    CAPA_OFICIAL_PUBLICA = "capa_oficial_publica"  # capa GIS publicada por la institución


# Fuentes cuyos datos no se redistribuyen sin autorización escrita (CLAUDE.md §11): las capas
# públicas no declaran licencia y los registros entregados por LOTAIP traen sus propias condiciones.
TIPOS_FUENTE_CON_AUTORIZACION = frozenset(
    {TipoFuente.CAPA_OFICIAL_PUBLICA.value, TipoFuente.REGISTRO_OFICIAL.value}
)


class ResolucionTemporal(StrEnum):
    """Qué tan exacta es `fecha_hora_corte`."""

    HORA = "hora"  # hora de corte del reporte institucional
    HORA_APROXIMADA = "hora_aproximada"  # cota superior (p. ej., hora de publicación de la nota)
    DIA = "dia"  # solo se conoce la fecha; la hora guardada es 00:00 y no significa nada


class MetodoRevision(StrEnum):
    """Cómo aprobó una persona el registro (transparencia sobre la revisión humana)."""

    INDIVIDUAL = "individual"  # la persona vio el registro y su ubicación uno a uno
    # La persona aprobó en bloque registros que pasaron todas las verificaciones automáticas,
    # tras inspeccionar una muestra y el mapa del bloque.
    LOTE_VERIFICADO = "lote_tras_verificacion_automatica"
    # La persona vio juntos, en mapa y tabla, todos los registros pendientes de un mismo lugar.
    POR_LUGAR = "por_lugar"


PROFUNDIDAD_MAXIMA_CM = 300
_TOLERANCIA_FUTURO = timedelta(hours=1)

# Patrones de datos personales evidentes (CLAUDE.md §2.8). No es exhaustivo: la revisión
# humana sigue siendo obligatoria.
_PATRONES_PERSONALES = {
    "teléfono": re.compile(r"(?<!\d)(?:\+?593[\s-]?)?0?9\d(?:[\s-]?\d){7}(?!\d)"),
    "correo electrónico": re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),
    "cuenta de red social": re.compile(r"(?<![\w.])@[A-Za-z0-9_]{2,}"),
    "cédula": re.compile(r"(?<!\d)\d{10}(?!\d)"),
}


# Cuentas institucionales que sí pueden citarse.
CUENTAS_INSTITUCIONALES = {"@segura_ep"}


def buscar_datos_personales(texto: str | None) -> list[str]:
    """Devuelve los tipos de datos personales evidentes encontrados en `texto`."""
    if not texto:
        return []
    for cuenta in CUENTAS_INSTITUCIONALES:
        texto = re.sub(re.escape(cuenta) + r"\b", "", texto, flags=re.IGNORECASE)
    return [nombre for nombre, patron in _PATRONES_PERSONALES.items() if patron.search(texto)]


def ahora_local() -> datetime:
    return datetime.now(ZONA_HORARIA)


@dataclass
class EventoAnegacion:
    """Un lugar mencionado como anegado en una fuente, a una hora de corte dada."""

    fecha_hora_corte: datetime
    toponimo_original: str
    institucion_informante: str
    url_fuente: str
    fecha_consulta: date
    tipo_fuente: TipoFuente
    tipo_ubicacion: TipoUbicacion | None = None
    geometria: BaseGeometry | None = None  # EPSG:32717
    precision_m: int | None = None
    metodo_geocodificacion: str | None = None
    profundidad_cm: int | None = None
    causa_mencionada: CausaMencionada | None = None
    revisado_por_persona: bool = False
    notas: str | None = None
    id_boletin: str | None = None  # agrupa los lugares transcritos de una misma fuente
    resolucion_temporal: ResolucionTemporal = ResolucionTemporal.HORA
    licencia: str = "Hechos extraídos de fuente pública; ver url_fuente"
    calidad: str | None = None
    metodo_revision: MetodoRevision | None = None
    descartado: bool = False  # una persona decidió excluirlo (se conserva para trazabilidad)
    # La propia fuente se contradice sobre la fecha: el lugar vale para el historial del punto,
    # pero el registro no se une a la lluvia ni a la marea de un día concreto.
    fecha_incierta: bool = False
    motivo_descarte: str | None = None
    huella_fuente: str | None = None  # resumen de los hechos de la fuente al importar
    id_registro: str = field(default_factory=lambda: str(uuid.uuid4()))
    fecha_ingesta: datetime = field(default_factory=ahora_local)

    def __post_init__(self) -> None:
        self._normalizar()
        self._validar()

    # ------------------------------------------------------------------ normalización
    def _normalizar(self) -> None:
        if isinstance(self.tipo_fuente, str):
            self.tipo_fuente = _enum(TipoFuente, self.tipo_fuente, "tipo_fuente")
        if isinstance(self.tipo_ubicacion, str):
            self.tipo_ubicacion = _enum(TipoUbicacion, self.tipo_ubicacion, "tipo_ubicacion")
        if isinstance(self.resolucion_temporal, str):
            self.resolucion_temporal = _enum(
                ResolucionTemporal, self.resolucion_temporal, "resolucion_temporal"
            )
        if isinstance(self.metodo_revision, str):
            self.metodo_revision = _enum(MetodoRevision, self.metodo_revision, "metodo_revision")
        if isinstance(self.causa_mencionada, str):
            self.causa_mencionada = _enum(
                CausaMencionada, self.causa_mencionada, "causa_mencionada"
            )
        self.toponimo_original = (self.toponimo_original or "").strip()
        self.institucion_informante = (self.institucion_informante or "").strip()
        self.url_fuente = (self.url_fuente or "").strip()
        if self.notas is not None:
            self.notas = self.notas.strip() or None
        for nombre in ("fecha_hora_corte", "fecha_ingesta"):
            valor = getattr(self, nombre)
            if not isinstance(valor, datetime):
                raise ErrorValidacion(f"{nombre} debe ser fecha y hora (datetime).")
            if valor.tzinfo is None or valor.utcoffset() is None:
                raise ErrorValidacion(
                    f"{nombre} no tiene zona horaria. Indique el desfase (America/Guayaquil, "
                    "UTC−5); no se asume ninguno."
                )
            setattr(self, nombre, valor.astimezone(ZONA_HORARIA))

    # ------------------------------------------------------------------ validación
    def _validar(self) -> None:
        try:
            uuid.UUID(self.id_registro)
        except (ValueError, TypeError, AttributeError) as error:
            raise ErrorValidacion("id_registro debe ser un UUID.") from error

        if not self.toponimo_original:
            raise ErrorValidacion("toponimo_original es obligatorio.")
        if not self.institucion_informante:
            raise ErrorValidacion("institucion_informante es obligatoria.")
        if not re.match(r"^https?://\S+$", self.url_fuente):
            raise ErrorValidacion("url_fuente debe ser un enlace http(s) a la fuente.")
        if isinstance(self.fecha_consulta, datetime) or not isinstance(self.fecha_consulta, date):
            raise ErrorValidacion("fecha_consulta debe ser una fecha (date), sin hora.")

        ahora = ahora_local()
        if self.fecha_hora_corte > ahora + _TOLERANCIA_FUTURO:
            raise ErrorValidacion("fecha_hora_corte está en el futuro.")
        if self.fecha_consulta > ahora.date():
            raise ErrorValidacion("fecha_consulta está en el futuro.")
        if self.fecha_consulta < self.fecha_hora_corte.date():
            raise ErrorValidacion("fecha_consulta es anterior a la fecha del boletín.")

        if self.resolucion_temporal == ResolucionTemporal.DIA and (
            self.fecha_hora_corte.hour or self.fecha_hora_corte.minute
        ):
            raise ErrorValidacion(
                "Con resolucion_temporal = 'dia' la hora debe ser 00:00 (no se inventa una hora)."
            )

        self._validar_ubicacion()

        if self.profundidad_cm is not None:
            if isinstance(self.profundidad_cm, bool) or not isinstance(self.profundidad_cm, int):
                raise ErrorValidacion("profundidad_cm debe ser un entero o None.")
            if not 0 < self.profundidad_cm <= PROFUNDIDAD_MAXIMA_CM:
                raise ErrorValidacion(
                    f"profundidad_cm fuera de rango (1–{PROFUNDIDAD_MAXIMA_CM}). Si la fuente no "
                    "la da, use None, nunca 0."
                )
        if not isinstance(self.revisado_por_persona, bool):
            raise ErrorValidacion("revisado_por_persona debe ser booleano.")
        if self.descartado and not (self.motivo_descarte or "").strip():
            raise ErrorValidacion("Un registro descartado necesita motivo_descarte.")

        for nombre in ("toponimo_original", "notas", "motivo_descarte"):
            hallados = buscar_datos_personales(getattr(self, nombre))
            if hallados:
                raise ErrorValidacion(
                    f"{nombre} parece contener datos personales ({', '.join(hallados)}). "
                    "Elimínelos antes de guardar."
                )

    def _validar_ubicacion(self) -> None:
        campos = {
            "geometria": self.geometria,
            "tipo_ubicacion": self.tipo_ubicacion,
            "precision_m": self.precision_m,
            "metodo_geocodificacion": self.metodo_geocodificacion,
        }
        presentes = [k for k, v in campos.items() if v is not None]
        if not presentes:
            return  # ubicación desconocida: válido, pero no publicable
        if len(presentes) != len(campos):
            faltan = sorted(set(campos) - set(presentes))
            raise ErrorValidacion(
                "Ubicación incompleta: si hay geometría también deben constar "
                f"{', '.join(faltan)} (o todos en None si es desconocida)."
            )
        if isinstance(self.precision_m, bool) or not isinstance(self.precision_m, int):
            raise ErrorValidacion("precision_m debe ser un entero.")
        if self.precision_m <= 0:
            raise ErrorValidacion("precision_m debe ser positiva.")
        if not isinstance(self.geometria, BaseGeometry) or self.geometria.is_empty:
            raise ErrorValidacion("geometria debe ser una geometría shapely no vacía.")
        if not self.geometria.is_valid:
            raise ErrorValidacion("geometria inválida (p. ej., polígono que se autointersecta).")
        if self.geometria.geom_type not in {"Point", "Polygon", "MultiPolygon"}:
            raise ErrorValidacion("geometria debe ser punto o polígono.")
        xmin, ymin, xmax, ymax = CAJA_CANTON_32717
        gx0, gy0, gx1, gy1 = self.geometria.bounds
        if gx0 < xmin or gx1 > xmax or gy0 < ymin or gy1 > ymax:
            raise ErrorValidacion(
                "geometria fuera del cantón Guayaquil en EPSG:32717. ¿Se pasaron grados "
                "(EPSG:4326) o se invirtieron latitud y longitud?"
            )

    # ------------------------------------------------------------------ utilidades
    @property
    def ubicacion_conocida(self) -> bool:
        return self.geometria is not None

    def motivos_no_publicable(self, autorizados: frozenset[str] | None = None) -> list[str]:
        """Motivos por los que el registro no puede publicarse.

        `autorizados`: tipos de fuente con autorización de redistribución (por defecto, los de
        `datos/referencia/autorizaciones_redistribucion.yaml`).
        """
        motivos = []
        if self.descartado:
            motivos.append(f"descartado: {self.motivo_descarte}")
        if not self.revisado_por_persona:
            motivos.append("no revisado por una persona")
        if not self.ubicacion_conocida:
            motivos.append("ubicación desconocida")
        tipo = str(self.tipo_fuente)
        if tipo in TIPOS_FUENTE_CON_AUTORIZACION:
            if autorizados is None:
                from guayaquil_resiliente.configuracion import tipos_fuente_autorizados

                autorizados = tipos_fuente_autorizados()
            if tipo not in autorizados:
                motivos.append(
                    "la fuente no autoriza redistribuir (falta autorización escrita, "
                    "ver datos/referencia/autorizaciones_redistribucion.yaml)"
                )
        return motivos

    @property
    def publicable(self) -> bool:
        return not self.motivos_no_publicable()

    def a_diccionario(self) -> dict:
        datos = asdict(self)
        for clave, valor in datos.items():
            if isinstance(valor, StrEnum):
                datos[clave] = valor.value
        datos["geometria"] = self.geometria
        return datos


def _enum(clase: type[StrEnum], valor: str, nombre: str) -> StrEnum:
    try:
        return clase(valor)
    except ValueError as error:
        permitidos = ", ".join(m.value for m in clase)
        raise ErrorValidacion(f"{nombre} inválido: {valor!r}. Permitidos: {permitidos}.") from error
