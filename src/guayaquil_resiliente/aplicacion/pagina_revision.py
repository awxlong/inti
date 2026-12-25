"""Revisión humana asistida: aprobar en bloque lo verificado y decidir uno a uno lo dudoso.

La lógica (funciones sin Streamlit) se prueba en `pruebas/prueba_pagina_revision.py`; la
interfaz (`mostrar`) solo la usa.
"""

from __future__ import annotations

import random
import re
import unicodedata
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


PREFIJO_ZONA = "zona:"
PREFIJO_FUENTE = "fuente:"
# Lo único que hoy puede salir en el sitio público (CLAUDE.md §11): hechos de notas de prensa.
BUSQUEDA_PUBLICABLES = PREFIJO_FUENTE + "prensa"


def casos_destacados(ruta: Path | None = None, n: int = 3) -> dict[str, str]:
    """{etiqueta: «zona:<id>»} de los casos del contraste con el mapa oficial (los citados en el
    README y en el video). Vacío si aún no se ha generado el contraste."""
    import json

    from guayaquil_resiliente.analisis.contraste_mapas import RUTA_CONTRASTE

    ruta = ruta or RUTA_CONTRASTE
    if not ruta.exists():
        return {}
    casos = json.loads(ruta.read_text("utf-8")).get("fuera_de_muestra", {}).get("casos", [])
    return {f"{c['nombre'].title()} (zona de 1 km)": PREFIJO_ZONA + c["zona"] for c in casos[:n]}


def zona_de(r: EventoAnegacion) -> str | None:
    """Zona de 1 km del pronóstico y del contraste (misma fórmula)."""
    from guayaquil_resiliente.analisis.pronostico import TAMANO_ZONA_M

    if r.geometria is None:
        return None
    p = r.geometria.representative_point()
    return f"{int(p.x // TAMANO_ZONA_M)}_{int(p.y // TAMANO_ZONA_M)}"


def sin_tildes(texto: str) -> str:
    descompuesto = unicodedata.normalize("NFD", texto or "")
    return "".join(c for c in descompuesto if unicodedata.category(c) != "Mn").upper()


@dataclass
class ResultadoLugar:
    verificados: list[EventoAnegacion]  # pasaron todas las verificaciones: se aprueban aquí
    dudosos: list[tuple[EventoAnegacion, list[str]]]  # con sus motivos
    casos: list[Caso] = field(default_factory=list)  # los casos dudosos, para decidirlos aquí

    @property
    def total(self) -> int:
        return len(self.verificados) + len(self.dudosos)


def buscar_por_lugar(p: Pendientes, texto: str) -> ResultadoLugar:
    """Registros pendientes cuyo topónimo contiene `texto` (sin distinguir tildes ni mayúsculas)
    o, si `texto` es «zona:<id>», los de esa zona de 1 km. Ordenados por fecha."""
    texto = (texto or "").strip()
    if texto.startswith(PREFIJO_FUENTE):
        tipo = texto[len(PREFIJO_FUENTE) :]

        def coincide(r: EventoAnegacion) -> bool:
            return str(r.tipo_fuente) == tipo
    elif texto.startswith(PREFIJO_ZONA):
        zona = texto[len(PREFIJO_ZONA) :]

        def coincide(r: EventoAnegacion) -> bool:
            return zona_de(r) == zona
    else:
        clave = sin_tildes(texto)
        if len(clave) < 3:
            return ResultadoLugar([], [])

        def coincide(r: EventoAnegacion) -> bool:
            return clave in sin_tildes(r.toponimo_original)

    verificados = sorted((r for r in p.lote if coincide(r)), key=lambda r: r.fecha_hora_corte)
    dudosos = sorted(
        ((r, c.motivos) for c in p.casos for r in c.registros if coincide(r)),
        key=lambda par: par[0].fecha_hora_corte,
    )
    casos = [c for c in p.casos if any(coincide(r) for r in c.registros)]
    return ResultadoLugar(verificados, dudosos, casos)


def aprobar_por_lugar(almacen: Almacen, registros: list[EventoAnegacion]) -> int:
    return almacen.marcar_revisados([r.id_registro for r in registros], MetodoRevision.POR_LUGAR)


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

    t0, t1, t2, t3 = st.tabs(
        [
            "Por lugar",
            f"1 · Aprobar en bloque ({len(p.lote)})",
            f"2 · Uno a uno ({len(p.casos)})",
            f"3 · Lluvia ({len(lluvia)})",
        ]
    )
    with t0:
        _pestana_lugar(st, pd, ruta_bd, p)
    with t1:
        _pestana_lote(st, pd, ruta_bd, p.lote, evaluaciones)
    with t2:
        _pestana_casos(st, pd, ruta_bd, p.casos)
    with t3:
        from guayaquil_resiliente.aplicacion.pagina_lluvia import mostrar as mostrar_lluvia

        mostrar_lluvia(lluvia)


def _pestana_lugar(st, pd, ruta_bd, p: Pendientes) -> None:  # pragma: no cover
    st.markdown("Revise juntos todos los registros pendientes de un lugar.")
    destacados = casos_destacados()
    if destacados:
        st.markdown("**Empiece por los casos citados en el README y en el video:**")
        for col, (nombre, clave) in zip(
            st.columns(len(destacados)), destacados.items(), strict=True
        ):
            if col.button(nombre):
                st.session_state["buscar_lugar"] = clave
    if st.button("📰 Lo que sí puede salir en el sitio público (notas de prensa)"):
        st.session_state["buscar_lugar"] = BUSQUEDA_PUBLICABLES
    texto = st.text_input(
        "El lugar contiene (sin importar tildes ni mayúsculas), o «zona:<id>»", key="buscar_lugar",
        placeholder="p. ej., COLIBRI, MONTE SINAI, AV. DEL BOMBERO",
    )  # fmt: skip
    res = buscar_por_lugar(p, texto)
    if not texto:
        return
    if not res.total:
        st.info("No hay registros pendientes con ese lugar (puede que ya estén revisados).")
        return
    todos = res.verificados + [r for r, _ in res.dudosos]
    puntos = [
        dict(zip(("latitud", "longitud"), _punto_web(r.geometria), strict=True))
        for r in todos
        if r.geometria is not None
    ]
    if puntos:
        st.map(pd.DataFrame(puntos), latitude="latitud", longitude="longitud", size=80, zoom=13)
    filas = [
        {"fecha": describir_fecha(r), "lugar": r.toponimo_original, "± m": r.precision_m,
         "verificación": "pasó todas", "institución": r.institucion_informante,
         "fuente": r.url_fuente}
        for r in res.verificados
    ] + [
        {"fecha": describir_fecha(r), "lugar": r.toponimo_original, "± m": r.precision_m,
         "verificación": "DUDA: " + "; ".join(m), "institución": r.institucion_informante,
         "fuente": r.url_fuente}
        for r, m in res.dudosos
    ]  # fmt: skip
    st.dataframe(
        pd.DataFrame(filas), hide_index=True, width="stretch",
        column_config={"fuente": st.column_config.LinkColumn("fuente", display_text="abrir")},
    )  # fmt: skip
    if any(r.tipo_fuente == "capa_oficial_publica" for r in todos):
        st.info(
            "Estos registros vienen de la capa pública de SEGURA EP. Al aprobarlos quedan "
            "revisados (sirven para citar el caso y para el análisis), pero **no saldrán en el "
            "sitio público** hasta registrar la autorización escrita de SEGURA EP en "
            "`datos/referencia/autorizaciones_redistribucion.yaml`."
        )
    if res.verificados:
        ok = st.checkbox(
            f"Revisé en el mapa y en la tabla los {len(res.verificados)} registros verificados "
            "de este lugar (abrí al menos un enlace)."
        )
        etiqueta = f"✅ Aprobar {len(res.verificados)} registros"
        if st.button(etiqueta, type="primary", disabled=not ok):
            with Almacen(ruta_bd) as almacen:
                n = aprobar_por_lugar(almacen, res.verificados)
            st.success(f"Aprobados {n} registros.")
            st.rerun()
    if res.casos:
        st.divider()
        st.markdown(
            f"**{len(res.casos)} caso(s) de este lugar con una duda.** Decídalos aquí, uno tras "
            "otro (también aparecen en «2 · Uno a uno»):"
        )
        _pestana_casos(st, pd, ruta_bd, res.casos, prefijo="lugar_")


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


def _pestana_casos(st, pd, ruta_bd, casos, prefijo: str = "") -> None:  # pragma: no cover
    if not casos:
        st.success("No hay casos pendientes.")
        return
    saltados = st.session_state.setdefault(prefijo + "saltados", [])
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
        key=f"{prefijo}op_{caso.clave}",
    )
    manual = None
    if elegida["clave"] == "manual":
        a, b, c = st.columns([3, 1, 1])
        texto = a.text_input(
            "Coordenadas «latitud, longitud»",
            key=f"{prefijo}co_{caso.clave}",
            help="En Google Maps: clic derecho sobre el lugar → copiar las cifras.",
        )
        prec = b.number_input("Precisión (m)", 10, 5000, 100, 10, key=f"{prefijo}pr_{caso.clave}")
        tipo = c.selectbox(
            "Tipo", ["interseccion", "tramo_via", "sector"], key=f"{prefijo}ti_{caso.clave}"
        )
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
            key=f"{prefijo}fe_{caso.clave}",
            label_visibility="collapsed",
        ).startswith("Aprobar el lugar")

    b1, b2, b3 = st.columns(3)
    if b1.button(
        "✅ Aprobar",
        type="primary",
        key=f"{prefijo}ap_{caso.clave}",
        disabled=elegida["clave"] == "manual" and manual is None,
    ):
        with Almacen(ruta_bd) as almacen:
            aprobar_caso(almacen, caso, elegida, manual, fecha_incierta)
        st.rerun()
    motivo = b2.selectbox(
        "Motivo de descarte",
        MOTIVOS_DESCARTE,
        key=f"{prefijo}md_{caso.clave}",
        label_visibility="collapsed",
    )
    if b2.button("🗑️ Descartar", key=f"{prefijo}de_{caso.clave}"):
        with Almacen(ruta_bd) as almacen:
            descartar_caso(almacen, caso, motivo)
        st.rerun()
    if b3.button("⏭️ Saltar por ahora", key=f"{prefijo}sa_{caso.clave}"):
        saltados.append(caso.clave)
        st.rerun()
