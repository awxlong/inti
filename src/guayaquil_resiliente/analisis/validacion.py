"""Métricas de validación temporal (CLAUDE.md §6.4).

Todas reciben arreglos ya separados por fecha: nunca se mezclan días de ajuste y de evaluación.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd


def wilson(exitos: int, n: int, z: float = 1.96) -> tuple[float | None, float | None]:
    """Intervalo de Wilson del 95 % para una frecuencia «exitos de n». Sin datos: (None, None)."""
    if n <= 0:
        return None, None
    p = exitos / n
    centro = (p + z * z / (2 * n)) / (1 + z * z / n)
    margen = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centro - margen), min(1.0, centro + margen)


def brier(y: np.ndarray, p: np.ndarray) -> float:
    return float(np.mean((np.asarray(p, float) - np.asarray(y, float)) ** 2))


def auc(y: np.ndarray, puntaje: np.ndarray) -> float | None:
    """Área bajo la curva ROC (Mann-Whitney). None si solo hay una clase."""
    y = np.asarray(y).astype(bool)
    if y.all() or not y.any():
        return None
    rangos = pd.Series(np.asarray(puntaje, float)).rank().to_numpy()
    n1, n0 = y.sum(), (~y).sum()
    return float((rangos[y].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def exhaustividad_y_precision_en_k(
    tabla: pd.DataFrame, columna: str, k: int
) -> tuple[float | None, float | None]:
    """Media por día con reportes de: fracción de zonas reportadas que estaban en el top-k
    (exhaustividad@k) y fracción del top-k que fue reportada (precisión@k).

    `tabla` tiene columnas `dia`, `y` (0/1) y la columna de puntaje.
    """
    exh, prec = [], []
    for _, g in tabla.groupby("dia"):
        positivos = int(g["y"].sum())
        if positivos == 0:
            continue
        # Desempate determinista por zona: un puntaje constante no favorece a nadie en particular.
        top = g.sort_values([columna, "zona"], ascending=[False, True]).head(k)
        aciertos = int(top["y"].sum())
        exh.append(aciertos / positivos)
        prec.append(aciertos / min(k, len(g)))
    if not exh:
        return None, None
    return float(np.mean(exh)), float(np.mean(prec))


def calibracion(y: np.ndarray, p: np.ndarray, cortes=(0, 0.001, 0.005, 0.01, 0.05, 1.0)) -> list:
    """Frecuencia observada por tramo de probabilidad estimada (curva de calibración)."""
    y, p = np.asarray(y, float), np.asarray(p, float)
    filas = []
    for a, b in zip(cortes[:-1], cortes[1:], strict=True):
        m = (p >= a) & (p < b) if b < 1 else (p >= a)
        if m.sum():
            filas.append(
                {
                    "tramo": f"{a:g}–{b:g}",
                    "n": int(m.sum()),
                    "media_estimada": float(p[m].mean()),
                    "frecuencia_observada": float(y[m].mean()),
                }
            )
    return filas


def spearman(a: np.ndarray, b: np.ndarray) -> float | None:
    a, b = pd.Series(np.asarray(a, float)), pd.Series(np.asarray(b, float))
    if len(a) < 3 or a.nunique() < 2 or b.nunique() < 2:
        return None
    return float(a.rank().corr(b.rank()))
