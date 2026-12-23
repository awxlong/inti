"""Revisión humana asistida: aprobar en bloque lo verificado y decidir uno a uno lo dudoso.

La lógica (funciones sin Streamlit) se prueba en `pruebas/prueba_pagina_revision.py`; la
interfaz (`mostrar`) solo la usa.
"""

from __future__ import annotations

import random
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from shapely.geometry import Point

from guayaquil_resiliente.esquemas import EventoAnegacion, MetodoRevision
from guayaquil_resiliente.geografia.reproyeccion import a_web, lonlat_a_analisis
from guayaquil_resiliente.inventario.almacenamiento import Almacen
from guayaquil_resiliente.inventario.revision import ALTA

MOTIVOS_DESCARTE = [
    "No describe una anegación (otro tipo de evento)",
    "Duplicado de otro registro",
    "Fecha contradictoria que no puedo resolver",
    "Ubicación imposible de determinar y sin valor para el inventario",
    "Contiene datos personales que no se pueden depurar",
    "Otro motivo",
]
COLOR_ACTUAL, COLOR_ALTERNATIVA = "#1f77b4", "#ff7f0e"


@dataclass
class Caso:
    """Uno o varios registros pendientes que se deciden juntos (mismo lugar transcrito)."""

    registros: list[EventoAnegacion]
    motivos: list[str] = field(default_factory=list)
    verificaciones: list[str] = field(default_factory=list)
    alternativas: list[dict] = field(default_factory=list)
    sugerencia: dict | None = None  # opción preseleccionada por la verificación automática

    @property
    def clave(self) -> str:
        return self.registros[0].id_registro

    @property
    def ids(self) -> list[str]:
        return [r.id_registro for r in self.registros]


@dataclass
class Pendientes:
    lote: list[EventoAnegacion]
    casos: list[Caso]
    sin_evaluar: list[EventoAnegacion]

    @property
    def total(self) -> int:
        return len(self.lote) + sum(len(c.registros) for c in self.casos) + len(self.sin_evaluar)


def clasificar(almacen: Almacen) -> Pendientes:
    evaluaciones = almacen.leer_evaluaciones()
    lote, sin_evaluar, casos = [], [], {}
    for r in almacen.leer():
        if r.revisado_por_persona:
            continue
        ev = evaluaciones.get(r.id_registro)
        if ev is None:
            sin_evaluar.append(r)
        elif ev["confianza"] == ALTA:
            lote.append(r)
        else:
            # Los reportes transcritos del mismo lugar se deciden juntos; los de la capa
            # oficial traen coordenadas propias y se deciden uno a uno.
            k = r.id_registro if r.tipo_fuente == "capa_oficial_publica" else r.toponimo_original
            if k not in casos:
                casos[k] = Caso(
                    [],
                    ev["motivos"],
                    ev["verificaciones"],
                    ev["alternativas"],
                    ev.get("sugerencia"),
                )
            casos[k].registros.append(r)
    return Pendientes(lote, list(casos.values()), sin_evaluar)


def indice_sugerido(caso: Caso, opciones: list[dict]) -> int:
    """Posición de la opción sugerida; sin sugerencia, la primera."""
    clave = (caso.sugerencia or {}).get("opcion")
    return next((i for i, o in enumerate(opciones) if o["clave"] == clave), 0)


def opciones_ubicacion(caso: Caso) -> list[dict]:
    """Opciones de ubicación para la persona revisora, en orden de presentación."""
    r = caso.registros[0]
    opciones = []
    if r.geometria is not None:
        opciones.append(
            {
                "clave": "actual",
                "letra": "●",
                "color": COLOR_ACTUAL,
                "etiqueta": (
                    f"Mantener la ubicación actual ({r.metodo_geocodificacion}, ±{r.precision_m} m)"
                ),
                "ubicacion": None,
                "geometria": r.geometria,
                "precision_m": r.precision_m,
            }
        )
    for i, a in enumerate(caso.alternativas):
        letra = chr(ord("A") + i)
        geometria = Point(a["x"], a["y"])
        opciones.append(
            {
                "clave": f"alt{i}",
                "letra": letra,
                "color": COLOR_ALTERNATIVA,
                "etiqueta": f"{letra}: {a['etiqueta']} (±{a['precision_m']} m)",
                "ubicacion": {
                    "geometria": geometria,
                    "tipo_ubicacion": a["tipo_ubicacion"],
                    "precision_m": int(a["precision_m"]),
                    "metodo_geocodificacion": f"revision_humana:{a['metodo']}",
                },
                "geometria": geometria,
                "precision_m": int(a["precision_m"]),
            }
        )
    opciones.append(
        {
            "clave": "manual",
            "letra": "✎",
            "etiqueta": "Otra ubicación: pegar coordenadas (p. ej., desde Google Maps)",
        }
    )
    opciones.append(
        {
            "clave": "desconocida",
            "letra": "∅",
            "etiqueta": "Ubicación desconocida (se conserva el registro, pero no sale en el mapa)",
        }
    )
    return opciones


_COORDENADAS = re.compile(
    r"^\s*\(?\s*(-?\d{1,2}(?:\.\d+)?)\s*[,;\s]\s*(-?\d{1,3}(?:\.\d+)?)\s*\)?\s*$"
)


def ubicacion_desde_texto(texto: str, precision_m: int, tipo: str) -> dict:
    """«-2.1894, -79.8891» (latitud, longitud como las copia Google Maps) → ubicación EPSG:32717."""
    m = _COORDENADAS.match(texto or "")
    if not m:
        raise ValueError("Escriba «latitud, longitud», p. ej. -2.1894, -79.8891.")
    lat, lon = float(m[1]), float(m[2])
    if not (-3.2 < lat < -1.8 and -80.6 < lon < -79.5):
        raise ValueError(
            "Esas coordenadas no están en el cantón Guayaquil. ¿Invirtió latitud y "
            "longitud? La latitud va primero y ronda -2,2."
        )
    if precision_m <= 0:
        raise ValueError("La precisión debe ser positiva.")
    return {
        "geometria": Point(*lonlat_a_analisis(lon, lat)),
        "tipo_ubicacion": tipo,
        "precision_m": int(precision_m),
        "metodo_geocodificacion": "revision_humana:manual",
    }


def tiene_duda_de_fecha(caso: Caso) -> bool:
    return any(m.startswith("La fecha ") for m in caso.motivos)


def aprobar_caso(
    almacen: Almacen,
    caso: Caso,
    opcion: dict,
    manual: dict | None = None,
    fecha_incierta: bool = False,
) -> int:
    """Aplica la decisión a todos los registros del caso. Devuelve cuántos se aprobaron."""
    for r in caso.registros:
        if fecha_incierta:
            almacen.marcar_fecha_incierta(r.id_registro)
        if opcion["clave"] == "actual":
            almacen.marcar_revisados([r.id_registro], MetodoRevision.INDIVIDUAL)
        elif opcion["clave"] == "manual":
            if manual is None:
                raise ValueError("Falta la ubicación manual.")
            almacen.corregir_ubicacion(r.id_registro, manual)
        elif opcion["clave"] == "desconocida":
            almacen.corregir_ubicacion(r.id_registro, None)
        else:
            almacen.corregir_ubicacion(r.id_registro, opcion["ubicacion"])
    return len(caso.registros)


def descartar_caso(almacen: Almacen, caso: Caso, motivo: str) -> int:
    for r in caso.registros:
        almacen.descartar(r.id_registro, motivo)
    return len(caso.registros)


def aprobar_lote(almacen: Almacen, ids: list[str]) -> int:
    return almacen.marcar_revisados(ids, MetodoRevision.LOTE_VERIFICADO)


def resumen_verificaciones(lote: list[EventoAnegacion], evaluaciones: dict) -> list[tuple]:
    """[(tipo de verificación, n)] para explicar qué se comprobó en el bloque."""
    c: Counter = Counter()
    for r in lote:
        for v in evaluaciones.get(r.id_registro, {}).get("verificaciones", []):
            c[re.sub(r"\d[\d,.]*\s*k?m|\b[A-ZÁÉÍÓÚÑ]{3,}(?:\s+[A-ZÁÉÍÓÚÑ]{2,})*\b", "…", v)] += 1
    return c.most_common()


def describir_fecha(r: EventoAnegacion) -> str:
    if r.resolucion_temporal == "dia":
        return f"{r.fecha_hora_corte:%d-%m-%Y} (solo fecha)"
    aprox = " aprox." if r.resolucion_temporal == "hora_aproximada" else ""
    return f"{r.fecha_hora_corte:%d-%m-%Y %H:%M}{aprox}"


def _punto_web(geometria) -> tuple[float, float]:
    p = a_web(geometria.representative_point())
    return p.y, p.x


# ---------------------------------------------------------------------- interfaz
def mostrar(ruta_bd: Path) -> None:  # pragma: no cover - interfaz (probada con AppTest)
    import pandas as pd
    import streamlit as st

    with Almacen(ruta_bd) as almacen:
        p = clasificar(almacen)
        evaluaciones = almacen.leer_evaluaciones()

    from guayaquil_resiliente.aplicacion.pagina_lluvia import filas_por_revisar

    lluvia = filas_por_revisar()
    st.subheader("Revisión pendiente")
    c1, c2, c3 = st.columns(3)
    c1.metric("Aprobables en bloque", len(p.lote))
    c2.metric("Para decidir uno a uno", len(p.casos))
    c3.metric("Datos de lluvia por revisar", len(lluvia))
    if p.sin_evaluar:
        st.info(
            f"{len(p.sin_evaluar)} registros aún no pasan por la verificación automática: "
            "ejecute `scripts/actualizar_todo.py` o `scripts/importar_fuentes_publicas.py`."
        )
    if not (p.lote or p.casos or lluvia):
        st.success("No hay nada pendiente. ¡Gracias!")
        return

    t1, t2, t3 = st.tabs(
        [
            f"1 · Aprobar en bloque ({len(p.lote)})",
            f"2 · Uno a uno ({len(p.casos)})",
            f"3 · Lluvia ({len(lluvia)})",
        ]
    )
    with t1:
        _pestana_lote(st, pd, ruta_bd, p.lote, evaluaciones)
    with t2:
        _pestana_casos(st, pd, ruta_bd, p.casos)
    with t3:
        from guayaquil_resiliente.aplicacion.pagina_lluvia import mostrar as mostrar_lluvia

        mostrar_lluvia(lluvia)


def _pestana_lote(st, pd, ruta_bd, lote, evaluaciones) -> None:  # pragma: no cover
    if not lote:
        st.success("No hay registros para aprobar en bloque.")
        return
    st.markdown(
        f"Estos **{len(lote)} registros** pasaron **todas** las verificaciones automáticas. "
        "Mire el mapa y la muestra; si nada le llama la atención, apruébelos de una vez. "
        "Quedará constancia de que se aprobaron en bloque tras la verificación automática."
    )
    with st.expander("Qué se verificó"):
        for texto, n in resumen_verificaciones(lote, evaluaciones):
            st.write(f"- {n} × {texto}")
    puntos = [
        dict(zip(("latitud", "longitud"), _punto_web(r.geometria), strict=True))
        for r in lote
        if r.geometria is not None
    ]
    if puntos:
        st.map(pd.DataFrame(puntos), latitude="latitud", longitude="longitud", size=60)
    semilla = st.session_state.setdefault("semilla_muestra", random.randint(0, 10_000))
    muestra = random.Random(semilla).sample(lote, min(12, len(lote)))
    st.markdown("**Muestra al azar** (abra algunos enlaces para comprobar):")
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "fecha": describir_fecha(r),
                    "lugar": r.toponimo_original,
                    "institución": r.institucion_informante,
                    "± m": r.precision_m,
                    "fuente": r.url_fuente,
                }
                for r in muestra
            ]
        ),
        hide_index=True,
        width="stretch",
        column_config={"fuente": st.column_config.LinkColumn("fuente", display_text="abrir")},
    )
    if st.button("Otra muestra"):
        st.session_state["semilla_muestra"] = random.randint(0, 10_000)
        st.rerun()
    confirmo = st.checkbox("Revisé el mapa y la muestra, y apruebo el bloque completo.")
    if st.button(f"✅ Aprobar {len(lote)} registros", type="primary", disabled=not confirmo):
        with Almacen(ruta_bd) as almacen:
            n = aprobar_lote(almacen, [r.id_registro for r in lote])
        st.success(f"Aprobados {n} registros.")
        st.rerun()


def _pestana_casos(st, pd, ruta_bd, casos) -> None:  # pragma: no cover
    if not casos:
        st.success("No hay casos pendientes.")
        return
    saltados = st.session_state.setdefault("saltados", [])
    orden = [c for c in casos if c.clave not in saltados] + [
        c for c in casos if c.clave in saltados
    ]
    caso = orden[0]
    r = caso.registros[0]
    st.progress(1 / len(casos), text=f"Quedan {len(casos)} casos")
    st.markdown(f"### {r.toponimo_original}")
    fechas = " · ".join(
        f"{describir_fecha(x)} ({x.institucion_informante})" for x in caso.registros
    )
    st.write(f"**Reportado:** {fechas}")
    if len(caso.registros) > 1:
        st.caption(f"La decisión se aplicará a los {len(caso.registros)} registros de este lugar.")
    st.link_button("Abrir la fuente", r.url_fuente)
    for m in caso.motivos:
        st.warning(m)
    if r.notas:
        st.caption(f"Notas: {r.notas}")
    if caso.verificaciones:
        with st.expander("Verificaciones que sí pasó"):
            for v in caso.verificaciones:
                st.write(f"- {v}")

    opciones = opciones_ubicacion(caso)
    puntos = [
        {
            "latitud": la,
            "longitud": lo,
            "color": o["color"],
            "radio": max(30, o["precision_m"]),
            "opción": o["letra"],
        }
        for o in opciones
        if o.get("geometria") is not None
        for la, lo in [_punto_web(o["geometria"])]
    ]
    if puntos:
        st.map(
            pd.DataFrame(puntos),
            latitude="latitud",
            longitude="longitud",
            color="color",
            size="radio",
        )
        st.caption(
            "Azul = ubicación actual; naranja = alternativas (A, B…). El círculo es la precisión."
        )
    sugerida = indice_sugerido(caso, opciones)
    if (caso.sugerencia or {}).get("opcion"):
        st.info(
            f"Sugerencia: **{opciones[sugerida]['etiqueta']}**. {caso.sugerencia['razon']} "
            "Si está de acuerdo, pulse «Aprobar»."
        )
    elif caso.sugerencia:
        st.info(caso.sugerencia["razon"])
    elegida = st.radio(
        "¿Qué ubicación es la correcta?",
        opciones,
        index=sugerida,
        format_func=lambda o: o["etiqueta"],
        key=f"op_{caso.clave}",
    )
    manual = None
    if elegida["clave"] == "manual":
        a, b, c = st.columns([3, 1, 1])
        texto = a.text_input(
            "Coordenadas «latitud, longitud»",
            key=f"co_{caso.clave}",
            help="En Google Maps: clic derecho sobre el lugar → copiar las cifras.",
        )
        prec = b.number_input("Precisión (m)", 10, 5000, 100, 10, key=f"pr_{caso.clave}")
        tipo = c.selectbox("Tipo", ["interseccion", "tramo_via", "sector"], key=f"ti_{caso.clave}")
        if texto:
            try:
                manual = ubicacion_desde_texto(texto, int(prec), tipo)
            except ValueError as error:
                st.error(str(error))

    fecha_incierta = False
    if tiene_duda_de_fecha(caso):
        st.markdown("**¿Qué hacer con la fecha?**")
        st.caption(
            "La fuente se contradice y no hay forma de saber cuál es la buena. El lugar sí "
            "sirve para el historial del punto, pero un registro sin fecha segura no puede unirse "
            "a la lluvia ni a la marea de ese día."
        )
        fecha_incierta = st.radio(
            "Fecha",
            [
                "Aprobar el lugar y marcar la fecha como incierta (recomendado)",
                "Aprobar con la fecha del campo FECHA (solo si la verificó en otra fuente)",
            ],
            key=f"fe_{caso.clave}",
            label_visibility="collapsed",
        ).startswith("Aprobar el lugar")

    b1, b2, b3 = st.columns(3)
    if b1.button(
        "✅ Aprobar",
        type="primary",
        key=f"ap_{caso.clave}",
        disabled=elegida["clave"] == "manual" and manual is None,
    ):
        with Almacen(ruta_bd) as almacen:
            aprobar_caso(almacen, caso, elegida, manual, fecha_incierta)
        st.rerun()
    motivo = b2.selectbox(
        "Motivo de descarte", MOTIVOS_DESCARTE, key=f"md_{caso.clave}", label_visibility="collapsed"
    )
    if b2.button("🗑️ Descartar", key=f"de_{caso.clave}"):
        with Almacen(ruta_bd) as almacen:
            descartar_caso(almacen, caso, motivo)
        st.rerun()
    if b3.button("⏭️ Saltar por ahora", key=f"sa_{caso.clave}"):
        saltados.append(caso.clave)
        st.rerun()
