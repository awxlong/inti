"""Cola de revisión de la lluvia leída de los boletines del INAMHI (solo lo inusual)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from guayaquil_resiliente import configuracion
from guayaquil_resiliente.analisis import control_lluvia


def ruta_diarios() -> Path:
    return configuracion.PROCESADOS / "lluvia_boletines_diarios.parquet"


def tabla_controlada(ruta: Path | None = None) -> pd.DataFrame:
    ruta = ruta or ruta_diarios()
    if not ruta.exists():
        return pd.DataFrame()
    decisiones = control_lluvia.leer_decisiones(configuracion.PROCESADOS / "revision_lluvia.json")
    return control_lluvia.controlar_diarios(pd.read_parquet(ruta), decisiones)


def filas_por_revisar(ruta: Path | None = None) -> list[dict]:
    df = tabla_controlada(ruta)
    if df.empty:
        return []
    return df[df["estado"] == "por_revisar"].to_dict("records")


def mostrar(filas: list[dict]) -> None:  # pragma: no cover - interfaz
    import streamlit as st

    df = tabla_controlada()
    aviso = control_lluvia.aviso_desactualizado(df) if not df.empty else None
    if aviso:
        st.info(aviso)
    if not filas:
        st.success("Toda la lluvia leída de los boletines pasó los controles automáticos.")
        return
    st.markdown(
        "Estos valores se leyeron de los PDF del INAMHI pero algo es inusual. Compárelos "
        "con el boletín y apruebe o descarte. Mientras tanto no se usan."
    )
    ruta_decisiones = configuracion.PROCESADOS / "revision_lluvia.json"
    for f in filas:
        k = control_lluvia.clave(f)
        valor = (
            "traza"
            if f.get("traza")
            else ("sin dato" if pd.isna(f["precipitacion_mm"]) else f"{f['precipitacion_mm']} mm")
        )
        with st.container(border=True):
            st.markdown(
                f"**{f['estacion']}** · {pd.Timestamp(f['inicio']):%d-%m-%Y %H:%M} → "
                f"{pd.Timestamp(f['fin']):%d-%m-%Y %H:%M} · **{valor}**"
            )
            st.warning(f["motivos"])
            st.caption(f"Archivo original: datos/originales/inamhi/boletines/{f['archivo']}")
            c1, c2 = st.columns(2)
            if c1.button("✅ El valor es correcto", key=f"la_{k}"):
                control_lluvia.guardar_decision(k, "aprobado", ruta=ruta_decisiones)
                st.rerun()
            if c2.button("🗑️ Descartar (error de lectura)", key=f"ld_{k}"):
                control_lluvia.guardar_decision(
                    k, "descartado", "error de lectura del PDF", ruta=ruta_decisiones
                )
                st.rerun()
