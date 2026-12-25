"""Sección «Lo que el mapa estático no marca» de la herramienta interna.

Lee `datos/procesados/contraste_mapas.json` (generado por
`scripts/contrastar_mapas_oficiales.py`). Uso interno: muestra derivados de capas de SEGURA EP sin
licencia declarada.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from guayaquil_resiliente.analisis import contraste_mapas as cm

# Colores con significado fijo; la leyenda y las tablas repiten la información en texto (§9.7).
GRIS_MAPA = [120, 120, 120, 150]
AZUL_POSTERIOR = [37, 99, 235, 170]
NARANJA_FUERA = [234, 88, 12, 200]
ROJO_CASO = [185, 28, 28, 255]


def cargar(ruta: Path = cm.RUTA_CONTRASTE) -> dict | None:
    return json.loads(ruta.read_text("utf-8")) if ruta.exists() else None


def capas_del_mapa(r: dict) -> dict[str, pd.DataFrame]:
    """Separa los puntos del mapa en: marcas oficiales al año de corte, marcas añadidas después,
    zonas reportadas fuera del mapa de ese año y casos que la lista señaló tras el corte."""
    anio = r["anio_mapa"]
    marcas = pd.DataFrame(r.get("marcas", []), columns=["lon", "lat", "anio"])
    posterior = marcas.anio.notna() & (marcas.anio.astype("float") > anio)
    zonas = pd.DataFrame(r.get("zonas", []))
    fuera = zonas[zonas.fuera_de_mapa] if not zonas.empty else zonas
    casos = pd.DataFrame(r.get("fuera_de_muestra", {}).get("casos", []))
    return {
        "mapa_al_corte": marcas[~posterior],
        "mapa_posterior": marcas[posterior],
        "fuera": fuera,
        "casos": casos,
    }


def tabla_caso(caso: dict) -> pd.DataFrame:
    return pd.DataFrame(caso["detalle"]).rename(
        columns={
            "dia": "Día con reporte",
            "lluvia_imerg_mm": "Lluvia IMERG del día (mm, ≈10 km)",
            "pleamar_m": "Pleamar máxima INOCAR (m)",
            "puesto": "Puesto en la lista del modelo",
        }
    )


def mostrar() -> None:  # pragma: no cover - interfaz
    import pydeck as pdk
    import streamlit as st

    st.title("Lo que el mapa estático no marca")
    st.error(
        "ESTIMACIÓN EXPERIMENTAL DEL PROYECTO, uso interno. No es una alerta ni un pronóstico "
        "oficial. En emergencias llame al 911."
    )
    r = cargar()
    if r is None:
        st.warning("Ejecute `uv run python scripts/contrastar_mapas_oficiales.py`.")
        return
    anio, c = r["anio_mapa"], r["fuera_de_muestra"]
    st.markdown(
        f"**Pregunta:** el modelo, ajustado **solo con datos hasta {anio}**, ¿señaló lugares que "
        f"ningún mapa público de vulnerabilidad de SEGURA EP marcaba en {anio}?"
    )
    if c.get("suficiente"):
        f, d = c["exhaustividad_fuera"], c["exhaustividad_dentro"]
        k1, k2, k3 = st.columns(3)
        k1.metric(
            f"Reportes fuera del mapa de {anio}",
            f"{c['reportes_fuera_de_mapa']} de {c['reportes_evaluacion']}",
        )
        k2.metric(
            "De esos, en la lista del modelo",
            f"{f['a']} de {f['b']}",
            help=f"Intervalo de Wilson 95 %: {f['ic_inf']:.2f}–{f['ic_sup']:.2f}",
        )
        k3.metric(
            "Dentro del mapa, en la lista",
            f"{d['a']} de {d['b']}",
            help=f"Intervalo de Wilson 95 %: {d['ic_inf']:.2f}–{d['ic_sup']:.2f}",
        )
        st.caption(
            f"Reportes posteriores a {anio}. «En la lista» = entre las {c['k']} primeras zonas de "
            f"{c['zonas_por_dia']} ese mismo día. Al azar se esperaría "
            f"≈{c['k'] / c['zonas_por_dia']:.2f} de los reportes en la lista."
        )
    capas = capas_del_mapa(r)
    puntos = [
        pdk.Layer("ScatterplotLayer", capas["mapa_al_corte"], get_position=["lon", "lat"],
                  get_fill_color=GRIS_MAPA, get_radius=60, pickable=False),
        pdk.Layer("ScatterplotLayer", capas["mapa_posterior"], get_position=["lon", "lat"],
                  get_fill_color=AZUL_POSTERIOR, get_radius=60, pickable=False),
        pdk.Layer("ScatterplotLayer", capas["fuera"], get_position=["lon", "lat"],
                  get_fill_color=NARANJA_FUERA, get_radius="120 + n_dias * 40", pickable=True),
    ]  # fmt: skip
    if not capas["casos"].empty:
        puntos.append(
            pdk.Layer("ScatterplotLayer", capas["casos"], get_position=["lon", "lat"],
                      get_line_color=ROJO_CASO, stroked=True, filled=False, line_width_min_pixels=3,
                      get_radius=700, pickable=True)
        )  # fmt: skip
    st.pydeck_chart(
        pdk.Deck(
            layers=puntos,
            initial_view_state=pdk.ViewState(longitude=-79.95, latitude=-2.15, zoom=10.3),
            map_style=None,
            tooltip={"text": "{nombre}\n{n_dias} días con reportes"},
        ),
        height=430,
    )
    st.markdown(
        f":gray[⬤] **Gris**: mapa oficial de vulnerabilidad como estaba en {anio} · "
        f":blue[⬤] **Azul**: marcas que SEGURA EP añadió después de {anio} · "
        f":orange[⬤] **Naranja**: zonas con reportes fechados que el mapa de {anio} no marcaba "
        f"(tamaño = días con reportes) · :red[◯] **Rojo**: zonas que el modelo puso en su lista "
        f"después de {anio}."
    )
    if c.get("casos"):
        st.subheader("Casos")
        nombres = [
            f"{k['nombre']} — en la lista {k['dias_en_top_k']} de {k['dias_reportados']} días"
            for k in c["casos"]
        ]
        i = st.selectbox("Caso", range(len(nombres)), format_func=nombres.__getitem__)
        k = c["casos"][i]
        incorporada = (
            f"SEGURA EP añadió una marca cercana en **{k['anio_incorporacion']}**."
            if k["anio_incorporacion"] else "Ninguna marca oficial cercana hasta hoy."
        )  # fmt: skip
        distancia = f"{k['dist_min_m']:,.0f}".replace(",", ".")
        st.markdown(
            f"Primer reporte fechado: **{k['primer_reporte']}**. En {anio}, la marca oficial más "
            f"cercana estaba a **{distancia} m**. {incorporada}"
        )
        st.dataframe(tabla_caso(k), hide_index=True, width="stretch")
    st.info(
        "Cómo leerlo: los reportes salen de la propia capa de eventos de SEGURA EP / SNGR, así que "
        "esto **no** muestra que SEGURA EP desconozca estos lugares; muestra que el mapa estático "
        "y el registro fechado no están unidos, y que unirlos señala antes dónde mirar. Del mapa "
        "solo se conoce el año de cada tramo, no el mes. Lo que ordena la lista es sobre todo el "
        "historial fechado de cada zona. No se compara con Amaru ni con Google Flood Hub: no hay "
        "archivo de lo que mostraron. Registros pendientes de revisión humana."
    )
    st.caption("Detalle y método: documentacion/contraste_mapas_oficiales.md")
