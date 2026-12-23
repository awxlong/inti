"""Página interna «Plan de vigilancia (experimental)»: pronóstico + borradores con revisión humana.

La lógica vive en `analisis/pronostico.py` y `analisis/plan_vigilancia.py`; aquí solo hay
interfaz y unas funciones auxiliares que se prueban sin Streamlit.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pandas as pd

from guayaquil_resiliente.analisis import plan_vigilancia as pv
from guayaquil_resiliente.analisis import pronostico as pr
from guayaquil_resiliente.configuracion import PROCESADOS, ZONA_HORARIA
from guayaquil_resiliente.ingesta import inocar

URL_PRONOSTICO_INAMHI = "https://www.inamhi.gob.ec/"  # portal oficial; pegar el enlace del boletín


def pleamar_del_dia(dia: date, ruta=inocar.RUTA_SERIE) -> tuple[float | None, str | None]:
    """Pleamar máxima predicha (INOCAR) del día local, o (None, None) si no está en la tabla."""
    if not ruta.exists():
        return None, None
    from guayaquil_resiliente.analisis.variables_marea import resumen_diario

    ext = pd.read_parquet(ruta)
    ext["fecha_hora"] = pd.to_datetime(ext["fecha_hora"]).dt.tz_convert(ZONA_HORARIA)
    r = resumen_diario(ext[ext.fecha_hora.dt.date == dia])
    if r.empty or pd.isna(r.pleamar_max_m.iloc[0]):
        return None, None
    return float(r.pleamar_max_m.iloc[0]), r.hora_pleamar_max.iloc[0]


def lluvia_previa_imerg(dia: date, ruta=None) -> float | None:
    """Suma IMERG de los 3 días previos (media de Guayaquil); None si falta alguno."""
    from guayaquil_resiliente.ingesta import nasa_imerg

    ruta = ruta or nasa_imerg.RUTA_DIARIA
    if not ruta.exists():
        return None
    serie = pr.lluvia_por_dia(pd.read_parquet(ruta))
    valores = [serie.get(dia - timedelta(days=k)) for k in (1, 2, 3)]
    return None if any(v is None for v in valores) else round(float(sum(valores)), 1)


def contexto_desde_pronostico(resultado: dict, fuente: str, hora_pleamar: str | None) -> dict:
    lista = resultado["lista"]
    zonas = []
    for f in lista.itertuples():
        zonas.append(
            {"zona": f.zona, "nombre": f.nombre, "orden": int(f.orden), "n_dias": int(f.n_dias),
             "a": None if pd.isna(f.a) else int(f.a), "b": None if pd.isna(f.b) else int(f.b)}
        )  # fmt: skip
    c = resultado["condiciones"]
    return {
        "fecha": resultado["fecha"],
        "lluvia_mm": float(c["lluvia_mm"]),
        "fuente_pronostico": fuente,
        "pleamar_m": float(c["pleamar_m"]),
        "hora_pleamar": hora_pleamar,
        "zonas": zonas,
    }


def mostrar() -> None:  # pragma: no cover - interfaz
    import streamlit as st

    st.title("Plan de vigilancia (experimental, uso interno)")
    st.error(
        "ESTIMACIÓN EXPERIMENTAL DEL PROYECTO. No es un pronóstico oficial ni una alerta. "
        "Sirve para decidir dónde inspeccionar primero. En emergencias llame al 911."
    )
    modelo = pr.ModeloPronostico.cargar()
    if modelo is None:
        st.warning(
            "Aún no hay modelo entrenado. Ejecute `uv run python scripts/entrenar_pronostico.py` "
            "(necesita la lluvia IMERG y las mareas del INOCAR descargadas)."
        )
        return
    t1, t2, t3, t4 = st.tabs(
        ["1 · Lista y borradores", "2 · Después del evento", "3 · Aprendizaje", "Validación"]
    )
    with t1:
        _pestana_plan(st, modelo)
    with t2:
        _pestana_resultado(st)
    with t3:
        _pestana_aprendizaje(st)
    with t4:
        _pestana_validacion(st, modelo)


def _pestana_plan(st, modelo) -> None:  # pragma: no cover
    version, catalogo = pv.cargar_catalogo()
    manana = datetime.now(ZONA_HORARIA).date() + timedelta(days=1)
    c1, c2, c3 = st.columns(3)
    dia = c1.date_input("Día", manana)
    lluvia = c2.number_input(
        "Lluvia pronosticada (mm en 24 h)", 0.0, 400.0, 0.0, 5.0,
        help="Transcriba el pronóstico OFICIAL del INAMHI. El proyecto no pronostica lluvia.",
    )  # fmt: skip
    marea, hora = pleamar_del_dia(dia)
    pleamar = c3.number_input(
        "Pleamar máxima (m, INOCAR)", 0.0, 6.0, float(marea or 0.0), 0.05,
        help="Se completa con la tabla del INOCAR (Guayaquil-Río) si el día está disponible.",
    )  # fmt: skip
    st.caption(
        f"Pleamar de la tabla INOCAR: {marea:.2f} m a las {hora}." if marea
        else "Ese día no está en la tabla de mareas descargada: escriba la pleamar a mano."
    )  # fmt: skip
    fuente = st.text_input(
        "Fuente del pronóstico de lluvia (enlace al boletín oficial)",
        placeholder=URL_PRONOSTICO_INAMHI,
    )
    previa = lluvia_previa_imerg(dia)
    if st.button("Calcular lista de zonas", type="primary", disabled=not fuente.strip()):
        st.session_state["pronostico"] = pr.pronosticar(modelo, dia, lluvia, pleamar, previa)
        st.session_state["fuente"] = fuente.strip()
        st.session_state.pop("par", None)
    if not fuente.strip():
        st.caption("Indique la fuente del pronóstico oficial para continuar.")
    res = st.session_state.get("pronostico")
    if not res:
        return
    for aviso in res["avisos"]:
        st.info(aviso)
    lista = res["lista"]
    st.subheader("Zonas a vigilar primero (orden relativo)")
    st.caption(f"{res['etiqueta']}. Frecuencia observada: {res['condicion_frecuencia']}.")
    tabla = pd.DataFrame(
        {
            "Orden": lista.orden,
            "Zona": lista.nombre,
            "Días con reportes previos": lista.n_dias,
            "Frecuencia observada": [
                f"{int(a)} de {int(b)} días" if pd.notna(b) and b else "sin días comparables"
                for a, b in zip(lista.a, lista.b, strict=True)
            ],
            "Intervalo 95 %": [
                f"{li:.2f}–{ls:.2f}" if pd.notna(li) else "—"
                for li, ls in zip(lista.ic_inf, lista.ic_sup, strict=True)
            ],
        }
    )
    st.dataframe(tabla, hide_index=True, width="stretch")
    st.map(lista.rename(columns={"lat": "latitude", "lon": "longitude"})[["latitude", "longitude"]])
    st.caption(
        "«No reportado» no significa «no anegado»: barrios con menos cobertura de reportes "
        "pueden quedar abajo en la lista aunque se aneguen (ver Datos y método)."
    )

    ctx = contexto_desde_pronostico(res, st.session_state["fuente"], hora)
    st.subheader("Borradores de plan")
    if st.button("Generar dos borradores para comparar"):
        with pv.RegistroPlanes() as reg, st.spinner("Generando con el modelo local…"):
            st.session_state["par"] = pv.generar_par(ctx, catalogo, reg)
    if "par" not in st.session_state:
        return
    a, b, nota = st.session_state["par"]
    if nota:
        st.warning(nota)
    columnas = st.columns(2) if b else [st.container()]
    for col, plan, nombre in zip(columnas, [a, b], ["A", "B"], strict=False):
        with col:
            st.markdown(f"#### Borrador {nombre}")
            st.markdown(pv.texto_plan(plan, catalogo, ctx))
            for r in plan.rechazos:
                st.caption(f"Filtro de seguridad: {r}")
    st.markdown("#### Su evaluación")
    opciones = ["A es mejor", "B es mejor", "Empate", "Ambos son malos"] if b else ["Evaluar A"]
    voto = st.radio("¿Cuál prefiere?", opciones, horizontal=True)
    cal = {}
    cols = st.columns(len(pv.CRITERIOS))
    etiquetas = {"util": "Útil", "basado_en_evidencia": "Basado en evidencia",
                 "respeta_limites": "Respeta límites", "claro": "Claro"}  # fmt: skip
    for col, criterio in zip(cols, pv.CRITERIOS, strict=True):
        cal[criterio] = col.slider(etiquetas[criterio], 1, 5, 3, key=f"cal_{criterio}")
    elegido = b if voto.startswith("B") else a
    edicion = st.text_area(
        "Versión corregida (opcional): edite el borrador como debería haber sido",
        pv.texto_plan(elegido, catalogo, ctx),
        height=220,
    )
    comentario = st.text_input("Comentario (opcional, sin datos personales)")
    if st.button("Guardar evaluación", type="primary"):
        preferido = {"A es mejor": "A", "B es mejor": "B", "Empate": "empate",
                     "Ambos son malos": "ninguno", "Evaluar A": "unico"}[voto]  # fmt: skip
        original = pv.texto_plan(elegido, catalogo, ctx)
        try:
            with pv.RegistroPlanes() as reg:
                reg.guardar_comparacion(
                    ctx, a, b, preferido, cal, version,
                    edicion if edicion.strip() != original.strip() else None, comentario,
                )  # fmt: skip
        except ValueError as error:
            st.error(str(error))
        else:
            st.success(
                "Guardado. Después del evento, registre en «Después del evento» qué se hizo y si "
                "sirvió: eso es lo que más enseña al sistema."
            )
            st.session_state.pop("par", None)


def _pestana_resultado(st) -> None:  # pragma: no cover
    _, catalogo = pv.cargar_catalogo()
    hoy = datetime.now(ZONA_HORARIA).date()
    with pv.RegistroPlanes() as reg:
        pendientes = reg.pendientes_de_resultado(hoy)
    if not pendientes:
        st.success("No hay planes pendientes de resultado.")
        return
    c = pendientes[0]
    st.write(f"Plan para el **{c['fecha_objetivo']}** (quedan {len(pendientes)}).")
    with pv.RegistroPlanes() as reg:
        plan = reg.elegido(c) or c["plan_a"]
    respuestas = {}
    valores = {"Sí": "si", "No": "no", "No sé": "no_se"}
    for a in plan["acciones"]:
        st.markdown(f"- {catalogo[a['id_accion']].texto}")
        x, y = st.columns(2)
        e = x.radio("¿Se hizo?", list(valores), index=2, horizontal=True,
                    key=f"e_{c['id']}_{a['id_accion']}")  # fmt: skip
        u = y.radio("¿Sirvió?", list(valores), index=2, horizontal=True,
                    key=f"u_{c['id']}_{a['id_accion']}")  # fmt: skip
        respuestas[a["id_accion"]] = (valores[e], valores[u])
    nombres = {z["zona"]: z["nombre"] for z in c["contexto"]["zonas"]}
    anegadas = st.multiselect(
        "Zonas de la lista que se anegaron (según una fuente; regístrela también en el inventario)",
        list(nombres), format_func=lambda z: nombres[z],
    )  # fmt: skip
    comentario = st.text_input("Comentario (opcional)", key=f"cr_{c['id']}")
    if st.button("Guardar resultado", type="primary"):
        with pv.RegistroPlanes() as reg:
            reg.guardar_resultado(c["id"], respuestas, anegadas, comentario)
        st.rerun()


def _pestana_aprendizaje(st) -> None:  # pragma: no cover
    version, catalogo = pv.cargar_catalogo()
    with pv.RegistroPlanes() as reg:
        pesos = reg.pesos_acciones()
        n = len(reg.comparaciones())
    st.write(f"{n} evaluaciones guardadas. Catálogo versión {version}.")
    st.dataframe(
        pd.DataFrame(
            [{"Acción": a.texto, "Valoración aprendida": round(pesos.get(a.id, 0.5), 2)}
             for a in catalogo.values()]
        ).sort_values("Valoración aprendida", ascending=False),
        hide_index=True, width="stretch",
    )  # fmt: skip
    st.caption(
        "0,5 = sin evidencia. Sube cuando una acción está en el borrador preferido o «sirvió» tras "
        "el evento, y baja en el caso contrario. Reordena el catálogo en ambos borradores."
    )
    if st.button("Exportar pares de preferencia (JSONL) para ajustar el modelo local"):
        ruta = PROCESADOS / "preferencias_plan.jsonl"
        with pv.RegistroPlanes() as reg:
            k = reg.exportar_preferencias(ruta, catalogo)
        st.success(f"{k} pares guardados en {ruta}. Ver documentacion/plan_vigilancia.md.")


def _pestana_validacion(st, modelo) -> None:  # pragma: no cover
    v = modelo.validacion or {}
    st.write(v.get("conclusion", "Sin validación."))
    if v.get("variantes"):
        st.dataframe(pd.DataFrame(v["variantes"]).T.drop(columns="variables"))
    st.caption("Detalle en documentacion/validacion_pronostico.md.")
