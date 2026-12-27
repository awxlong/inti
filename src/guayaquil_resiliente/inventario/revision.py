"""Verificación automática previa a la revisión humana.

Clasifica cada registro sin revisar en:

- `alta`: pasó todas las verificaciones; la persona puede aprobarlo **en bloque** tras mirar una
  muestra y el mapa del bloque (queda constancia con `metodo_revision`).
- `revisar`: alguna verificación falló o no pudo hacerse; la persona lo ve **uno a uno**, con los
  motivos y las ubicaciones alternativas que propone esta etapa.

Nada de esto marca `revisado_por_persona`: solo prepara y ordena el trabajo humano
(CLAUDE.md §6.1: toda geocodificación la revisa una persona).
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from statistics import median

from shapely.geometry import Point
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from guayaquil_resiliente.configuracion import ZONA_HORARIA
from guayaquil_resiliente.esquemas import EventoAnegacion, buscar_datos_personales
from guayaquil_resiliente.geografia.reproyeccion import lonlat_a_analisis
from guayaquil_resiliente.ingesta.arcgis_rest import leer_original
from guayaquil_resiliente.inventario.geocodificacion import EstadoGeocodificacion, Geocodificador

VERSION_REGLAS = "2026-12-22b"
# Si una de las dos coordenadas de la fuente está al menos esta distancia más cerca de su
# parroquia que la otra, se preselecciona (la persona confirma).
VENTAJA_SUGERENCIA_M = 1500
ALTA, REVISAR = "alta", "revisar"

# Umbrales elegidos tras revisar los 491 registros de la capa (ver metodologia.md):
UMBRAL_FUERA_PARROQUIA_M = 5000  # Monte Sinaí y otras expansiones quedan a 3–4,5 km del polígono
UMBRAL_ATIPICO_RURAL_M = 40000  # parroquias rurales extensas (Puná ≈ 50 km de largo)
UMBRAL_DIRECCION_M = 3000  # sector nombrado en la dirección vs punto de la fuente
REPETICION_SOSPECHOSA = 3  # misma coordenada exacta con direcciones distintas
PRECISION_MAX_ALTA_M = 300  # geocodificaciones propias más gruesas se revisan a mano

_MESES = [
    "ENERO",
    "FEBRERO",
    "MARZO",
    "ABRIL",
    "MAYO",
    "JUNIO",
    "JULIO",
    "AGOSTO",
    "SEPTIEMBRE",
    "OCTUBRE",
    "NOVIEMBRE",
    "DICIEMBRE",
]
# Palabras que suelen acompañar a nombres de personas o propietarios.
_PERSONA = re.compile(
    r"\b(?:SR|SRA|SRTA|SE[ÑN]OR(?:A|ITA)?|DON|DO[ÑN]A|PROPIEDAD\s+DE|PROPIETARI[OA]|VECIN[OA])\b\.?"
    # «FAMILIA PÉREZ» sí; «(FAMILIA 1)» o «SAGRADA FAMILIA DE NAZARET» no.
    r"|(?<!SAGRADA )\b(?:FAMILIA|FLIA)\.?\s+(?!DE\b|DEL\b)[A-ZÁÉÍÓÚÑ]{3,}",
    re.IGNORECASE,
)
_NUMERO_SUELTO = re.compile(r"(?:#|N[°º]|NO\.)\s*\d+", re.IGNORECASE)


@dataclass
class Evaluacion:
    id_registro: str
    confianza: str = ALTA
    motivos: list[str] = field(default_factory=list)  # por qué necesita revisión individual
    verificaciones: list[str] = field(default_factory=list)  # qué se comprobó y salió bien
    alternativas: list[dict] = field(default_factory=list)  # ubicaciones propuestas
    # {"opcion": "actual" | "alt0" | "desconocida", "razon": "..."}: se preselecciona en la
    # interfaz, pero siempre decide la persona.
    sugerencia: dict | None = None
    version_reglas: str = VERSION_REGLAS

    def fallo(self, motivo: str) -> None:
        self.confianza = REVISAR
        self.motivos.append(motivo)


def normalizar(texto: str | None) -> str:
    sin_tildes = unicodedata.normalize("NFKD", (texto or "").upper())
    return " ".join(sin_tildes.encode("ascii", "ignore").decode().split())


def alternativa(
    etiqueta: str, geometria: BaseGeometry, precision_m: int, tipo: str, metodo: str
) -> dict:
    p = geometria.representative_point()
    return {
        "etiqueta": etiqueta,
        "x": round(p.x, 1),
        "y": round(p.y, 1),
        "precision_m": int(precision_m),
        "tipo_ubicacion": tipo,
        "metodo": metodo,
    }


def verificar_privacidad(ev: Evaluacion, textos: list[str | None]) -> None:
    for texto in textos:
        if not texto:
            continue
        hallados = buscar_datos_personales(texto)
        if _PERSONA.search(texto):
            hallados.append("posible nombre de persona")
        if _NUMERO_SUELTO.search(texto):
            hallados.append("número que podría identificar una vivienda")
        if hallados:
            ev.fallo(f"Posible dato personal en «{texto}»: {', '.join(hallados)}.")
            return
    ev.verificaciones.append("sin datos personales evidentes en el texto")


# ---------------------------------------------------------------------- capa SEGURA EP
def poligonos_parroquias(ruta_capa_09: str | Path) -> dict[str, BaseGeometry]:
    """Parroquias urbanas del geoportal municipal (capa 9, campo `Nam`), por nombre normalizado."""
    partes: dict[str, list] = defaultdict(list)
    for e in leer_original(Path(ruta_capa_09)):
        nombre = normalizar(e["atributos"].get("Nam"))
        if nombre and e["geometria"] is not None:
            partes[nombre].append(e["geometria"])
    return {k: unary_union(v) for k, v in partes.items()}


def evaluar_eventos_segura(
    ruta_original: str | Path,
    ids_por_objeto: dict[int, str],
    parroquias: dict[str, BaseGeometry],
    geocodificador: Geocodificador | None = None,
) -> list[Evaluacion]:
    """Verifica la capa «Eventos de Inundaciones» con sus propios atributos.

    `ids_por_objeto`: OBJECTID → id_registro del inventario (solo se evalúan esos).
    """
    todas = [e for e in leer_original(Path(ruta_original)) if e["geometria"]]
    entidades = [e for e in todas if e["atributos"].get("OBJECTID") in ids_por_objeto]
    # Todas las filas de la capa, también las ya revisadas, para detectar LAT/LON copiados.
    geometrias = [(e["atributos"].get("OBJECTID"), e["geometria"]) for e in todas]

    # Coordenadas repetidas con direcciones distintas: posible ubicación por defecto.
    por_coordenada: dict[tuple, set] = defaultdict(set)
    for e in entidades:
        g = e["geometria"]
        por_coordenada[(round(g.x, 1), round(g.y, 1))].add(
            normalizar(e["atributos"].get("DIRECCION"))
        )

    # Mediana de cada parroquia (referencia interna para parroquias rurales).
    por_parroquia: dict[str, list] = defaultdict(list)
    for e in entidades:
        por_parroquia[_parroquia(e["atributos"])].append(e["geometria"])
    medianas = {
        k: Point(median(p.x for p in v), median(p.y for p in v))
        for k, v in por_parroquia.items()
        if len(v) >= 5
    }

    from guayaquil_resiliente.inventario.importacion import (
        DISCREPANCIA_ABSORBIBLE_M,
        DISCREPANCIA_TOLERADA_M,
        depurar_direccion,
        discrepancia_latlon,
        generalizar,
        latlon_genericas,
    )

    genericas = latlon_genericas(entidades)

    evaluaciones = []
    for e in entidades:
        a, g = e["atributos"], e["geometria"]
        ev = Evaluacion(ids_por_objeto[a["OBJECTID"]])
        parroquia = _parroquia(a)

        # 1. LAT/LON de la tabla frente a la geometría.
        d = discrepancia_latlon(a, g)
        clave = (round(a["LATITUD"], 6), round(a["LONGITUD"], 6)) if d is not None else None
        if d is None:
            ev.verificaciones.append("la fuente no trae LAT/LON para contrastar")
        elif d <= DISCREPANCIA_TOLERADA_M:
            ev.verificaciones.append("LAT/LON de la fuente coinciden con la geometría")
        elif clave in genericas:
            ev.verificaciones.append(
                f"LAT/LON difiere {_km(d)}, pero es una coordenada genérica que la tabla repite "
                f"con {genericas[clave]} direcciones distintas: se usa la geometría del punto"
            )
        elif d <= DISCREPANCIA_ABSORBIBLE_M:
            ev.verificaciones.append(
                f"LAT/LON difiere {_km(d)}: la diferencia se incorporó a la precisión"
            )
        else:
            ev.fallo(
                f"La propia fuente trae dos ubicaciones: la geometría del punto y sus "
                f"campos LAT/LON difieren en {_km(d)}. ¿Cuál es la correcta?"
            )
            otro = Point(*lonlat_a_analisis(a["LONGITUD"], a["LATITUD"]))
            ev.sugerencia = _sugerir_entre_coordenadas(
                g, otro, parroquias.get(parroquia) or medianas.get(parroquia), parroquia
            )
            if ev.sugerencia.get("opcion") is None:
                copia = latlon_copiado_de_otra_fila(otro, a["OBJECTID"], geometrias)
                if copia is not None:
                    ev.sugerencia = {
                        "opcion": "actual",
                        "razon": (
                            f"LAT/LON coincide (a {copia[1]:.0f} m) con la geometría de otra fila "
                            f"de la capa (OBJECTID {copia[0]}): parece copiado de ella. En esta "
                            "capa la geometría coincide siempre con X/Y y con otras filas del "
                            "mismo lugar."
                        ),
                    }
            ev.alternativas.append(
                alternativa(
                    "Según los campos LATITUD/LONGITUD de la fuente (generalizado a 200 m)",
                    generalizar(otro.x, otro.y),
                    200,
                    "sector",
                    "fuente_oficial_latlon_generalizada_200m",
                )
            )

        # 2. Parroquia declarada frente a la ubicación.
        dentro = [k for k, pol in parroquias.items() if pol.contains(g)]
        if parroquia in parroquias:
            if dentro and dentro[0] != parroquia:
                ev.fallo(f"Declara la parroquia {parroquia}, pero el punto cae en {dentro[0]}.")
            elif not dentro and parroquias[parroquia].distance(g) > UMBRAL_FUERA_PARROQUIA_M:
                d = parroquias[parroquia].distance(g)
                ev.fallo(f"El punto está a {_km(d)} de la parroquia declarada ({parroquia}).")
            else:
                ev.verificaciones.append(f"punto coherente con la parroquia {parroquia}")
        elif parroquia:
            if dentro:
                ev.fallo(
                    f"Declara la parroquia rural {parroquia}, pero el punto cae en la "
                    f"parroquia urbana {dentro[0]}."
                )
            elif parroquia in medianas and medianas[parroquia].distance(g) > UMBRAL_ATIPICO_RURAL_M:
                d = medianas[parroquia].distance(g)
                ev.fallo(f"El punto está a {_km(d)} del resto de registros de {parroquia}.")
            else:
                ev.verificaciones.append(f"punto coherente con los demás registros de {parroquia}")
        else:
            ev.fallo("La fuente no indica parroquia: no se puede contrastar la ubicación.")

        # 3. Fecha coherente con los campos AÑO y MES.
        instante = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(milliseconds=a["FECHA"])
        dia = instante.astimezone(ZONA_HORARIA).date()
        anio, mes = a.get("AÑO"), normalizar(a.get("MES"))
        problemas = []
        if anio not in (None, "") and str(anio).strip() != str(dia.year):
            problemas.append(f"AÑO = {anio}")
        if mes and mes in _MESES and _MESES.index(mes) + 1 != dia.month:
            problemas.append(f"MES = {a.get('MES')}")
        if problemas:
            ev.fallo(
                f"La fecha {dia:%d-%m-%Y} no coincide con {' y '.join(problemas)} de la misma fila."
            )
        else:
            ev.verificaciones.append("fecha coherente con los campos AÑO y MES")

        # 4. Coordenada repetida con direcciones distintas.
        n_dir = len(por_coordenada[(round(g.x, 1), round(g.y, 1))])
        if n_dir >= REPETICION_SOSPECHOSA:
            ev.fallo(
                f"La misma coordenada exacta aparece con {n_dir} direcciones distintas: "
                "puede ser una ubicación por defecto."
            )

        # 5. Sector nombrado en la dirección frente al punto.
        direccion = depurar_direccion(a.get("DIRECCION"))
        # (solo en parroquias urbanas: el diccionario no cubre barrios rurales y allí
        # confunde, p. ej., «Barrio Virgen del Cisne» de Tenguel con uno homónimo de la ciudad)
        if geocodificador is not None and direccion and parroquia in parroquias:
            _contrastar_direccion(ev, direccion, g, geocodificador)

        # 6. Privacidad del texto ya depurado.
        verificar_privacidad(ev, [direccion])
        evaluaciones.append(ev)
    return evaluaciones


COPIA_DE_OTRA_FILA_M = 150


def latlon_copiado_de_otra_fila(
    latlon: BaseGeometry, objectid, geometrias: list[tuple], umbral_m: float = COPIA_DE_OTRA_FILA_M
) -> tuple | None:
    """(OBJECTID, distancia) de otra fila cuya geometría coincide con este LAT/LON, o None.

    En la capa de eventos de SEGURA EP, la mayoría de los LAT/LON discordantes repiten la
    geometría de otro registro (error de copiar y pegar), según la revisión de dic-2026.
    """
    mejor = None
    for oid, geom in geometrias:
        if oid == objectid:
            continue
        d = geom.distance(latlon)
        if d <= umbral_m and (mejor is None or d < mejor[1]):
            mejor = (oid, d)
    return mejor


def _sugerir_entre_coordenadas(geom, latlon, referencia, parroquia: str) -> dict:
    """Preselecciona la coordenada coherente con la parroquia, si la diferencia es clara."""
    if referencia is None:
        return {"opcion": None, "razon": "Sin parroquia de referencia: no hay sugerencia."}
    dg, dl = referencia.distance(geom), referencia.distance(latlon)
    tipo = "polígono" if referencia.geom_type != "Point" else "resto de registros"
    if dl - dg >= VENTAJA_SUGERENCIA_M:
        return {
            "opcion": "actual",
            "razon": (
                f"La geometría está a {_km(dg)} de {parroquia} ({tipo}) y LAT/LON a {_km(dl)}."
            ),
        }
    if dg - dl >= VENTAJA_SUGERENCIA_M:
        return {
            "opcion": "alt0",
            "razon": (
                f"LAT/LON está a {_km(dl)} de {parroquia} ({tipo}) y la geometría a {_km(dg)}."
            ),
        }
    return {
        "opcion": None,
        "razon": (
            f"Ambas coordenadas son compatibles con {parroquia}: elija con su conocimiento local "
            "o deje la ubicación como desconocida."
        ),
    }


def _contrastar_direccion(
    ev: Evaluacion, direccion: str, punto: BaseGeometry, geo: Geocodificador
) -> None:
    lejanos, cercanos = [], 0
    for segmento in re.split(r"[,;]", direccion):
        segmento = segmento.strip()
        if len(segmento) < 5:
            continue
        r = geo.geocodificar(segmento)
        if r.estado != EstadoGeocodificacion.EXACTO or r.tipo_ubicacion != "sector":
            continue
        d = r.geometria.distance(punto)
        if d > UMBRAL_DIRECCION_M + (r.precision_m or 0):
            lejanos.append((segmento, d, r))
        else:
            cercanos += 1
    if lejanos and not cercanos:
        segmento, d, r = lejanos[0]
        ev.fallo(
            f"La dirección nombra «{segmento}», que el diccionario ubica a {_km(d)} del punto."
        )
        ev.alternativas.append(
            alternativa(
                f"«{segmento}» según el diccionario ({r.metodo_geocodificacion})",
                r.geometria,
                r.precision_m,
                r.tipo_ubicacion,
                r.metodo_geocodificacion,
            )
        )
    elif cercanos:
        ev.verificaciones.append("el sector nombrado en la dirección está cerca del punto")


def _parroquia(atributos: dict) -> str:
    p = normalizar(atributos.get("PARROQUIA"))
    p = {"XIMANA": "XIMENA"}.get(p, p)
    return re.sub(r"\s*\(?PROGRESO\)?$", "", p).strip()


def _km(metros: float) -> str:
    return f"{metros / 1000:.1f} km".replace(".", ",") if metros >= 1000 else f"{metros:.0f} m"


# ---------------------------------------------------------------------- reportes transcritos
METODOS_FIABLES = {"diccionario_interseccion", "diccionario_tramo_entre", "diccionario"}


def evaluar_transcritos(
    registros: list[EventoAnegacion], geocodificador: Geocodificador
) -> list[Evaluacion]:
    """Reportes transcritos de boletines o prensa (lugar geocodificado por el proyecto)."""
    evaluaciones = []
    for r in registros:
        ev = Evaluacion(r.id_registro)
        res = geocodificador.geocodificar(r.toponimo_original)
        if r.geometria is None:
            ev.fallo(f"Sin ubicación automática ({res.estado}): {res.mensaje}")
            for c in res.candidatos[:4]:
                t = c.toponimo
                ev.alternativas.append(
                    alternativa(
                        f"{t.nombre} ({t.tipo_ubicacion}, {t.fuente.split('_')[0]})",
                        t.geometria,
                        t.precision_m,
                        str(t.tipo_ubicacion),
                        "manual_desde_candidato",
                    )
                )
            if res.estado == EstadoGeocodificacion.EXACTO and res.geometria is not None:
                ev.alternativas.insert(
                    0,
                    alternativa(
                        f"Geocodificación actual: {res.metodo_geocodificacion}",
                        res.geometria,
                        res.precision_m,
                        str(res.tipo_ubicacion),
                        res.metodo_geocodificacion,
                    ),
                )
            ev.sugerencia = _sugerir_candidato(res)
        else:
            metodo = (r.metodo_geocodificacion or "").split("+")[0]
            if metodo not in METODOS_FIABLES or "+" in (r.metodo_geocodificacion or ""):
                ev.fallo(
                    f"Ubicación obtenida con un método menos fiable ({r.metodo_geocodificacion})."
                )
            elif (r.precision_m or 0) > PRECISION_MAX_ALTA_M:
                ev.fallo(f"Ubicación gruesa (±{r.precision_m} m) para un reporte de calle.")
            else:
                ev.verificaciones.append(
                    f"coincidencia exacta en el diccionario ({r.metodo_geocodificacion}, "
                    f"±{r.precision_m} m)"
                )
            if res.estado != EstadoGeocodificacion.EXACTO or (
                res.geometria is not None and res.geometria.distance(r.geometria) > 50
            ):
                ev.fallo("Al volver a geocodificar con el diccionario actual el resultado cambia.")
        verificar_privacidad(ev, [r.toponimo_original, r.notas])
        evaluaciones.append(ev)
    return evaluaciones


ACERCAMIENTO_SUGERIBLE_M = 100  # vías casi tocándose: falta un tramo en OSM


def _sugerir_candidato(res) -> dict | None:
    """Preselecciona un candidato solo si hay uno y es un cruce o tramo entre calles."""
    if len(res.candidatos) != 1:
        return None
    c = res.candidatos[0]
    if res.estado == EstadoGeocodificacion.DIFUSO and (
        "interseccion" in (res.metodo_geocodificacion or "")
        or "tramo_entre" in (res.metodo_geocodificacion or "")
    ):
        return {
            "opcion": "alt0",
            "razon": (
                "Las calles existen con nombres casi iguales y la combinación aparece en un solo "
                "lugar; confirme que es el que menciona la fuente."
            ),
        }
    if res.estado == EstadoGeocodificacion.DESCONOCIDO and c.puntaje <= ACERCAMIENTO_SUGERIBLE_M:
        return {
            "opcion": "alt0",
            "razon": (
                f"Las calles no se tocan en OpenStreetMap, pero quedan a {c.puntaje:.0f} m: "
                "probablemente falta un tramo en el mapa."
            ),
        }
    return None


# ---------------------------------------------------------------------- todo el inventario
def evaluar_inventario(
    almacen, geocodificador: Geocodificador, ruta_segura: Path | None, ruta_parroquias: Path | None
) -> dict[str, int]:
    """Evalúa los registros sin revisar y guarda el resultado. Devuelve el conteo por nivel."""
    from guayaquil_resiliente.inventario.importacion import ids_segura_por_objeto

    pendientes = [r for r in almacen.leer() if not r.revisado_por_persona]
    segura = {r.id_registro for r in pendientes if r.tipo_fuente == "capa_oficial_publica"}
    evaluaciones: list[Evaluacion] = []
    if segura and ruta_segura is not None:
        ids = {oid: i for oid, i in ids_segura_por_objeto(ruta_segura).items() if i in segura}
        parroquias = poligonos_parroquias(ruta_parroquias) if ruta_parroquias else {}
        evaluaciones += evaluar_eventos_segura(ruta_segura, ids, parroquias, geocodificador)
    evaluados = {e.id_registro for e in evaluaciones}
    otros = [r for r in pendientes if r.id_registro not in evaluados]
    evaluaciones += evaluar_transcritos(
        [r for r in otros if r.tipo_fuente != "capa_oficial_publica"], geocodificador
    )
    sin_regla = [r for r in otros if r.tipo_fuente == "capa_oficial_publica"]
    for r in sin_regla:  # p. ej., falta el original de la capa: no se puede verificar
        ev = Evaluacion(r.id_registro)
        ev.fallo("No se encontró el archivo original de la capa para verificarlo.")
        evaluaciones.append(ev)
    almacen.guardar_evaluaciones(evaluaciones)
    conteo = {ALTA: 0, REVISAR: 0}
    for e in evaluaciones:
        conteo[e.confianza] += 1
    return conteo
