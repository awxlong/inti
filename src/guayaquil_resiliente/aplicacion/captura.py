"""Herramienta interna de captura de boletines de anegación (Streamlit). CLAUDE.md §4, Fase 0.

Ejecutar con:  uv run python scripts/iniciar_captura.py

Flujo: datos del boletín → lista de lugares → geocodificación → revisión humana en mapa → guardar.
Solo se guardan HECHOS (lugar, hora de corte, institución, URL). No se copian textos ni imágenes.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, time
from pathlib import Path

from shapely.geometry import Point

from guayaquil_resiliente import AVISO_EXPERIMENTAL
from guayaquil_resiliente.configuracion import (
    PROCESADOS,
    RAIZ,
    RUTA_ALIAS,
    RUTA_INVENTARIO,
    RUTA_TOPONIMOS,
    RUTA_TOPONIMOS_OSM,
    ZONA_HORARIA,
)
from guayaquil_resiliente.esquemas import (
    CausaMencionada,
    EventoAnegacion,
    TipoFuente,
    TipoUbicacion,
)
from guayaquil_resiliente.geografia.reproyeccion import a_web, lonlat_a_analisis
from guayaquil_resiliente.inventario.geocodificacion import (
    Geocodificador,
    ResultadoGeocodificacion,
)

INSTITUCIONES = ["SEGURA EP", "ATM", "ECU 911", "Municipio de Guayaquil", "Interagua", "EMAPAG"]
ETIQUETAS_FUENTE = {
    TipoFuente.REGISTRO_OFICIAL: "Registro oficial entregado (LOTAIP)",
    TipoFuente.BOLETIN_OFICIAL: "Boletín oficial público",
    TipoFuente.PRENSA: "Nota de prensa que cita a una institución",
    TipoFuente.CAPA_OFICIAL_PUBLICA: "Capa GIS oficial publicada",
}
RUTA_TOPONIMOS_FICTICIOS = RAIZ / "pruebas" / "datos_ficticios" / "toponimos_ficticios.yaml"
RUTA_INVENTARIO_DEMO = PROCESADOS / "inventario_demo.duckdb"
OPCION_DESCONOCIDA = "Ubicación desconocida (no geocodificar)"
OPCION_MANUAL = "Coordenadas manuales (latitud, longitud)"


@dataclass
class Boletin:
    fecha: date
    hora_corte: time
    institucion: str
    tipo_fuente: TipoFuente
    url_fuente: str
    fecha_consulta: date
    causa_mencionada: CausaMencionada | None = None
    id_boletin: str = ""

    def __post_init__(self) -> None:
        self.id_boletin = self.id_boletin or str(uuid.uuid4())

    @property
    def fecha_hora_corte(self) -> datetime:
        return datetime.combine(self.fecha, self.hora_corte, tzinfo=ZONA_HORARIA)


@dataclass
class Decision:
    """Lo que la persona decidió para un lugar del boletín."""

    toponimo_original: str
    opcion: str  # índice de candidato como texto, OPCION_DESCONOCIDA u OPCION_MANUAL
    revisado: bool
    resultado: ResultadoGeocodificacion | None = None
    latitud: float | None = None
    longitud: float | None = None
    precision_manual_m: int | None = None
    tipo_manual: TipoUbicacion | None = None
    profundidad_cm: int | None = None
    notas: str | None = None


def separar_lugares(texto: str) -> list[str]:
    """Un lugar por línea; quita viñetas y duplicados exactos conservando el orden."""
    vistos, salida = set(), []
    for linea in (texto or "").splitlines():
        lugar = linea.strip().lstrip("-•*·").strip().rstrip(".;,").strip()
        if lugar and lugar.lower() not in vistos:
            vistos.add(lugar.lower())
            salida.append(lugar)
    return salida


def construir_registro(boletin: Boletin, decision: Decision) -> EventoAnegacion:
    """Convierte la decisión humana en un `EventoAnegacion` validado."""
    geometria = tipo = precision = metodo = None
    if decision.opcion == OPCION_MANUAL:
        if decision.latitud is None or decision.longitud is None:
            raise ValueError("Faltan las coordenadas manuales.")
        if not decision.precision_manual_m or decision.tipo_manual is None:
            raise ValueError("Indique la precisión y el tipo de ubicación de la coordenada manual.")
        x, y = lonlat_a_analisis(decision.longitud, decision.latitud)
        geometria, tipo = Point(x, y), decision.tipo_manual
        precision, metodo = int(decision.precision_manual_m), "manual"
    elif decision.opcion != OPCION_DESCONOCIDA:
        if decision.resultado is None:
            raise ValueError("No hay resultado de geocodificación para elegir un candidato.")
        candidato = decision.resultado.candidatos[int(decision.opcion)]
        geometria = candidato.geometria
        tipo = candidato.toponimo.tipo_ubicacion
        precision = candidato.precision_m
        metodo = decision.resultado.metodo_geocodificacion
        if decision.resultado.estado == "ambiguo":
            base = (
                "diccionario_interseccion" if tipo == TipoUbicacion.INTERSECCION else "diccionario"
            )
            metodo = f"{base}+eleccion_manual"
    return EventoAnegacion(
        fecha_hora_corte=boletin.fecha_hora_corte,
        toponimo_original=decision.toponimo_original,
        institucion_informante=boletin.institucion,
        url_fuente=boletin.url_fuente,
        fecha_consulta=boletin.fecha_consulta,
        tipo_fuente=boletin.tipo_fuente,
        tipo_ubicacion=tipo,
        geometria=geometria,
        precision_m=precision,
        metodo_geocodificacion=metodo,
        profundidad_cm=decision.profundidad_cm,
        causa_mencionada=boletin.causa_mencionada,
        revisado_por_persona=decision.revisado,
        notas=decision.notas,
        id_boletin=boletin.id_boletin,
    )


def modo_demostracion(ruta_toponimos: Path = RUTA_TOPONIMOS) -> bool:
    return not ruta_toponimos.exists()


# ---------------------------------------------------------------------- interfaz
def main() -> None:  # pragma: no cover - interfaz
    import pandas as pd
    import streamlit as st

    from guayaquil_resiliente.inventario.almacenamiento import Almacen

    st.set_page_config(page_title="Guayaquil Resiliente — Captura", layout="wide")
    demo = modo_demostracion()
    ruta_bd = RUTA_INVENTARIO_DEMO if demo else RUTA_INVENTARIO
    ruta_top = RUTA_TOPONIMOS_FICTICIOS if demo else RUTA_TOPONIMOS

    st.title("Guayaquil Resiliente — captura de boletines")
    st.warning(AVISO_EXPERIMENTAL)
    if demo:
        st.error(
            "**DEMOSTRACIÓN CON DATOS FICTICIOS.** No existe `datos/referencia/toponimos.yaml`. "
            "Los lugares del diccionario son inventados y los registros se guardan en una base "
            "aparte (`inventario_demo.duckdb`). Para el modo real ejecute "
            "`scripts/descargar_capas_municipales.py` y `scripts/construir_toponimos.py`."
        )

    @st.cache_resource
    def geocodificador(ruta: str, demo: bool) -> Geocodificador:
        if demo:
            return Geocodificador.desde_yaml(ruta)
        return Geocodificador.desde_referencia(ruta, RUTA_TOPONIMOS_OSM, RUTA_ALIAS)

    geo = geocodificador(str(ruta_top), demo)
    with Almacen(ruta_bd) as almacen:
        st.sidebar.metric("Registros en el inventario", almacen.contar())
    st.sidebar.caption(f"Base: `{ruta_bd}`")
    st.sidebar.caption(f"Diccionario: {len(geo.toponimos)} topónimos")
    st.sidebar.info(
        "Guarde solo hechos: lugar mencionado, hora de corte, institución, URL. No copie textos, "
        "fotos ni videos. No incluya nombres, teléfonos ni cuentas de particulares."
    )
    seccion = st.sidebar.radio("Sección", ["Capturar boletín", "Revisar registros"])
    if seccion == "Revisar registros":
        pagina_revision(ruta_bd)
        return

    st.subheader("1. Datos del boletín")
    c1, c2, c3 = st.columns(3)
    fecha = c1.date_input("Fecha del boletín", value=datetime.now(ZONA_HORARIA).date())
    hora = c1.time_input("Hora de corte (hora local de Guayaquil)", value=time(12, 0), step=300)
    institucion = c2.selectbox("Institución que informa", [*INSTITUCIONES, "Otra"])
    if institucion == "Otra":
        institucion = c2.text_input("Nombre de la institución")
    tipo_fuente = c2.selectbox(
        "Tipo de fuente",
        list(TipoFuente),
        format_func=lambda t: ETIQUETAS_FUENTE.get(t, t.value),
    )
    url = c3.text_input("Enlace a la fuente (URL)")
    fecha_consulta = c3.date_input("Fecha de consulta", value=datetime.now(ZONA_HORARIA).date())
    causa = c3.selectbox(
        "Causa mencionada por la fuente",
        [None, *CausaMencionada],
        format_func=lambda c: "— no la menciona —" if c is None else c.value,
    )
    texto = st.text_area(
        "2. Lugares mencionados (uno por línea, tal como los escribe la fuente)", height=160
    )

    if st.button("Geocodificar lugares", type="primary"):
        st.session_state["boletin"] = Boletin(
            fecha, hora, institucion, tipo_fuente, url, fecha_consulta, causa
        )
        st.session_state["resultados"] = [geo.geocodificar(t) for t in separar_lugares(texto)]

    resultados: list[ResultadoGeocodificacion] = st.session_state.get("resultados", [])
    if not resultados:
        return

    st.subheader("3. Revisión de cada lugar")
    decisiones: list[Decision] = []
    puntos = []
    for i, r in enumerate(resultados):
        etiqueta = {"exacto": "✅", "difuso": "⚠️", "ambiguo": "❓", "desconocido": "❌"}[r.estado]
        with st.expander(f"{etiqueta} {r.toponimo_original} — {r.estado}", expanded=True):
            st.caption(r.mensaje)
            opciones = [str(j) for j in range(len(r.candidatos))] + [
                OPCION_DESCONOCIDA,
                OPCION_MANUAL,
            ]

            def nombre_opcion(o: str, r=r) -> str:
                if o.isdigit():
                    c = r.candidatos[int(o)]
                    return (
                        f"{c.toponimo.nombre} · {c.toponimo.tipo_ubicacion.value} · "
                        f"±{c.precision_m} m · {c.puntaje:.0f}/100"
                    )
                return o

            por_defecto = 0 if r.estado == "exacto" else opciones.index(OPCION_DESCONOCIDA)
            opcion = st.radio(
                "Ubicación", opciones, index=por_defecto, key=f"op{i}", format_func=nombre_opcion
            )
            d = Decision(r.toponimo_original, opcion, False, r)
            if opcion == OPCION_MANUAL:
                m1, m2, m3, m4 = st.columns(4)
                d.latitud = m1.number_input("Latitud", value=-2.19, format="%.6f", key=f"la{i}")
                d.longitud = m2.number_input("Longitud", value=-79.89, format="%.6f", key=f"lo{i}")
                d.precision_manual_m = m3.number_input(
                    "Precisión (m)", min_value=10, value=300, step=10, key=f"pr{i}"
                )
                d.tipo_manual = m4.selectbox("Tipo", list(TipoUbicacion), key=f"ti{i}")
            if st.checkbox("La fuente indica profundidad", key=f"tp{i}"):
                d.profundidad_cm = int(
                    st.number_input("Profundidad (cm)", 1, 300, 20, key=f"pf{i}")
                )
            d.notas = st.text_input("Notas (sin datos personales)", key=f"no{i}") or None
            d.revisado = st.checkbox("Revisé esta ubicación", key=f"rv{i}")
            decisiones.append(d)
            try:
                reg = construir_registro(st.session_state["boletin"], d)
                if reg.geometria is not None:
                    p = a_web(reg.geometria.representative_point())
                    puntos.append(
                        {
                            "latitud": p.y,
                            "longitud": p.x,
                            "radio": reg.precision_m,
                            "lugar": reg.toponimo_original,
                        }
                    )
            except ValueError as error:
                st.error(str(error))

    if puntos:
        st.subheader("4. Mapa de revisión (el círculo es la precisión de la ubicación)")
        st.map(
            pd.DataFrame(puntos),
            latitude="latitud",
            longitude="longitud",
            size="radio",
            color="#1f77b480",
        )

    if st.button("Guardar en el inventario"):
        registros, errores = [], []
        for d in decisiones:
            try:
                registros.append(construir_registro(st.session_state["boletin"], d))
            except ValueError as error:
                errores.append(f"«{d.toponimo_original}»: {error}")
        if errores:
            st.error("No se guardó nada. Corrija:\n\n" + "\n\n".join(errores))
        else:
            with Almacen(ruta_bd) as almacen:
                n = almacen.guardar(registros)
            sin_revisar = sum(not r.revisado_por_persona for r in registros)
            st.success(f"Guardados {n} registros. Sin revisar (no publicables): {sin_revisar}.")
            st.session_state.pop("resultados", None)


def pagina_revision(ruta_bd: Path) -> None:  # pragma: no cover - interfaz
    """Revisión por lotes de registros importados («sin revisar»)."""
    import pandas as pd
    import streamlit as st

    from guayaquil_resiliente.inventario.almacenamiento import Almacen

    st.subheader("Revisión de registros importados")
    st.caption(
        "Marque solo lo que haya verificado contra la fuente (abra el enlace). Un registro "
        "revisado con ubicación conocida pasa a ser publicable. La ubicación desconocida sigue "
        "sin publicarse aunque esté revisada."
    )
    with Almacen(ruta_bd) as almacen:
        pendientes = [r for r in almacen.leer() if not r.revisado_por_persona]
    if not pendientes:
        st.success("No hay registros pendientes de revisión.")
        return
    filas = []
    for r in pendientes:
        punto = a_web(r.geometria.representative_point()) if r.geometria is not None else None
        filas.append(
            {
                "revisado": False,
                "fecha": r.fecha_hora_corte.strftime("%Y-%m-%d %H:%M")
                if r.resolucion_temporal != "dia"
                else r.fecha_hora_corte.strftime("%Y-%m-%d"),
                "resolución": r.resolucion_temporal.value,
                "institución": r.institucion_informante,
                "lugar (fuente)": r.toponimo_original,
                "tipo": r.tipo_ubicacion.value if r.tipo_ubicacion else "desconocido",
                "± m": r.precision_m,
                "método": r.metodo_geocodificacion,
                "fuente": r.url_fuente,
                "latitud": punto.y if punto else None,
                "longitud": punto.x if punto else None,
                "id": r.id_registro,
            }
        )
    df = pd.DataFrame(filas)
    st.write(f"{len(df)} registros pendientes.")
    editado = st.data_editor(
        df,
        hide_index=True,
        use_container_width=True,
        disabled=[c for c in df.columns if c != "revisado"],
        column_config={
            "fuente": st.column_config.LinkColumn("fuente"),
            "id": None,
            "latitud": None,
            "longitud": None,
        },
    )
    con_punto = editado.dropna(subset=["latitud"])
    if not con_punto.empty:
        st.map(
            con_punto.assign(radio=con_punto["± m"].astype(float)),
            latitude="latitud",
            longitude="longitud",
            size="radio",
            color="#d6272880",
        )
    if st.button("Guardar revisión", type="primary"):
        ids = editado.loc[editado["revisado"], "id"].tolist()
        with Almacen(ruta_bd) as almacen:
            n = almacen.marcar_revisados(ids)
        st.success(f"{n} registros marcados como revisados.")


if __name__ == "__main__":
    main()
