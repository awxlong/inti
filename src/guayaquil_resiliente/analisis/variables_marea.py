"""Variables de marea por día a partir de la serie de extremos del INOCAR (CLAUDE.md §4, Fase 2).

Las alturas son predicciones astronómicas con datum no indicado por la fuente: sirven para
comparar días entre sí, no como cota absoluta del agua en la ciudad.
"""

from __future__ import annotations

from datetime import date

import pandas as pd

from guayaquil_resiliente.configuracion import ZONA_HORARIA


def resumen_diario(extremos: pd.DataFrame) -> pd.DataFrame:
    """Una fila por día local: pleamar máxima (altura y hora), bajamar mínima y rango."""
    if extremos.empty:
        return pd.DataFrame(
            columns=[
                "fecha",
                "pleamar_max_m",
                "hora_pleamar_max",
                "bajamar_min_m",
                "rango_m",
                "n_extremos",
                "fase_lunar",
            ]
        )
    df = extremos.copy()
    df["fecha_hora"] = pd.to_datetime(df["fecha_hora"]).dt.tz_convert(ZONA_HORARIA)
    df["fecha"] = df["fecha_hora"].dt.date
    filas = []
    for dia, g in df.groupby("fecha"):
        p, b = g[g.tipo == "pleamar"], g[g.tipo == "bajamar"]
        fases = g["fase_lunar"].dropna() if "fase_lunar" in g else pd.Series(dtype=str)
        fila = {
            "fecha": dia,
            "n_extremos": len(g),
            "fase_lunar": fases.iloc[0] if len(fases) else None,
            "pleamar_max_m": None,
            "hora_pleamar_max": None,
            "bajamar_min_m": None,
            "rango_m": None,
        }
        if not p.empty:
            top = p.loc[p.altura_m.idxmax()]
            fila["pleamar_max_m"] = float(top.altura_m)
            fila["hora_pleamar_max"] = top.fecha_hora.strftime("%H:%M")
        if not b.empty:
            fila["bajamar_min_m"] = float(b.altura_m.min())
        if fila["pleamar_max_m"] is not None and fila["bajamar_min_m"] is not None:
            fila["rango_m"] = round(fila["pleamar_max_m"] - fila["bajamar_min_m"], 2)
        filas.append(fila)
    return pd.DataFrame(filas)


def pleamares_altas(
    extremos: pd.DataFrame, desde: date, hasta: date, umbral_m: float
) -> pd.DataFrame:
    """Pleamares ≥ umbral entre dos fechas (inclusive)."""
    df = extremos.copy()
    df["fecha_hora"] = pd.to_datetime(df["fecha_hora"]).dt.tz_convert(ZONA_HORARIA)
    dias = df["fecha_hora"].dt.date
    sel = (df.tipo == "pleamar") & (df.altura_m >= umbral_m) & (dias >= desde) & (dias <= hasta)
    return df[sel].sort_values("fecha_hora").reset_index(drop=True)


def percentil_pleamar(extremos: pd.DataFrame, q: float = 0.9) -> float:
    return float(extremos.loc[extremos.tipo == "pleamar", "altura_m"].quantile(q))


def dias_desde_sicigia(resumen: pd.DataFrame) -> pd.Series:
    """Días al cambio de fase de luna nueva o llena más cercano (aguaje ≈ 0–2 días).

    Usa solo las fases que marca la fuente; si no hay ninguna a ≤ 8 días queda NaN.
    """
    fechas = pd.to_datetime(resumen["fecha"])
    sicigias = fechas[resumen["fase_lunar"].isin(["luna nueva", "luna llena"])]
    if sicigias.empty:
        return pd.Series([float("nan")] * len(resumen), index=resumen.index)
    valores = []
    for f in fechas:
        d = (sicigias - f).abs().min().days
        valores.append(float(d) if d <= 8 else float("nan"))
    return pd.Series(valores, index=resumen.index)
