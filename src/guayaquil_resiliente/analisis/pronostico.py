"""Pronóstico experimental: qué zonas tienen más probabilidad relativa de ser REPORTADAS como
anegadas un día dado, según la lluvia, la marea y su historial (CLAUDE.md §4 Fase 3, §6.4).

Qué predice y qué no:

- La variable objetivo es «al menos un reporte de anegación en la zona ese día». No es la
  profundidad ni la gravedad: las fuentes públicas casi nunca la informan. «No reportado» no es
  «no anegado» (§6.3): el modelo aprende también dónde se reporta más. Para captar el cambio en el
  esfuerzo de reporte (hay muchos más reportes desde 2023), se incluye como variable el número de
  días con reportes en toda la ciudad durante los 365 días anteriores.
- Como aproximación a la **gravedad del evento** (a escala ciudad) se usa la suma de las
  probabilidades de todas las zonas: el número esperado de zonas reportadas.
- Las probabilidades no se muestran al público (§2.1): la interfaz usa el orden relativo y
  frecuencias observadas «a de b días» con su intervalo.

Unidad espacial: celdas de 1 km (EPSG:32717) con al menos un registro de precisión ≤ 1 km.
Lluvia: IMERG diario (día UTC), media de las celdas sobre Guayaquil; las zonas fuera de esas celdas
(p. ej., Tenguel, Posorja, Puná) no entran al modelo porque no hay lluvia descargada para ellas.
Marea: pleamar máxima predicha del día local (INOCAR, Guayaquil-Río).
"""

from __future__ import annotations

import math
import pickle
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from guayaquil_resiliente.analisis import validacion as val
from guayaquil_resiliente.analisis.variables_marea import resumen_diario
from guayaquil_resiliente.configuracion import PROCESADOS
from guayaquil_resiliente.esquemas import EventoAnegacion
from guayaquil_resiliente.geografia.reproyeccion import a_web

TAMANO_ZONA_M = 1000
PRECISION_MAXIMA_M = 1000
MINIMO_CELDAS_IMERG = 12  # de 15: con menos, la media de la ciudad no es fiable → sin dato
CAJA_LLUVIA = (-80.10, -2.40, -79.80, -1.90)  # lon/lat de las celdas IMERG descargadas
CORTE_POR_DEFECTO = date(2023, 12, 31)
RUTA_MODELO = PROCESADOS / "modelo_pronostico.pkl"
RUTA_VALIDACION = PROCESADOS / "validacion_pronostico.json"
ETIQUETA = "Estimación experimental del proyecto (no es un pronóstico oficial ni una alerta)"

VARIANTES = {
    "historial": ["historial", "esfuerzo"],  # línea base (a): frecuencia histórica de la zona
    "solo_lluvia": ["log_lluvia", "log_previa"],  # línea base (b)
    "solo_marea": ["pleamar_m"],  # línea base (c)
    "completo": [
        "historial",
        "esfuerzo",
        "log_lluvia",
        "log_previa",
        "pleamar_m",
        "lluvia_x_marea",
    ],
}


# ---------------------------------------------------------------------- insumos
def zonas_y_eventos(
    registros: list[EventoAnegacion], solo_revisados: bool = False
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(zonas, eventos). Excluye descartados, fechas inciertas, sin ubicación y ubicaciones
    gruesas (> 1 km), y zonas sin lluvia descargada."""
    filas = []
    for r in registros:
        if r.descartado or r.fecha_incierta or r.geometria is None:
            continue
        if (r.precision_m or 10**9) > PRECISION_MAXIMA_M:
            continue
        if solo_revisados and not r.revisado_por_persona:
            continue
        p = r.geometria.representative_point()
        filas.append(
            {
                "zona": f"{int(p.x // TAMANO_ZONA_M)}_{int(p.y // TAMANO_ZONA_M)}",
                "x": p.x,
                "y": p.y,
                "dia": r.fecha_hora_corte.date(),
                "lugar": r.toponimo_original,
            }
        )
    if not filas:
        vacio = pd.DataFrame(columns=["zona", "x", "y", "nombre", "n_registros", "lon", "lat"])
        return vacio, pd.DataFrame(columns=["zona", "dia"])
    df = pd.DataFrame(filas)
    zonas = []
    for zona, g in df.groupby("zona"):
        x, y = g.x.mean(), g.y.mean()
        w = a_web(_punto(x, y))
        nombre = Counter(_corto(t) for t in g.lugar).most_common(1)[0][0]
        zonas.append(
            {"zona": zona, "x": x, "y": y, "lon": w.x, "lat": w.y, "nombre": nombre,
             "n_registros": len(g), "n_dias": g.dia.nunique()}
        )  # fmt: skip
    zonas = pd.DataFrame(zonas)
    o, s, e, n = CAJA_LLUVIA
    zonas = zonas[zonas.lon.between(o, e) & zonas.lat.between(s, n)].reset_index(drop=True)
    eventos = df[df.zona.isin(zonas.zona)][["zona", "dia"]].drop_duplicates()
    return zonas, eventos.reset_index(drop=True)


def _punto(x: float, y: float):
    from shapely.geometry import Point

    return Point(x, y)


def _corto(texto: str, n: int = 60) -> str:
    texto = texto.split(" — ")[0].strip()
    return texto if len(texto) <= n else texto[: n - 1] + "…"


def lluvia_por_dia(imerg_diaria: pd.DataFrame) -> pd.Series:
    """Media diaria (mm) de las celdas IMERG por día UTC. Días incompletos → sin dato (no 0)."""
    if imerg_diaria.empty:
        return pd.Series(dtype=float)
    df = imerg_diaria.copy()
    df["dia"] = pd.to_datetime(df["inicio"], utc=True).dt.date
    df = df.sort_values("producto").drop_duplicates(["dia", "latitud", "longitud"], keep="first")
    g = df.groupby("dia")["precipitacion_mm"]
    media, n = g.mean(), g.count()
    return media.where(n >= MINIMO_CELDAS_IMERG).dropna()


def marea_por_dia(extremos: pd.DataFrame) -> pd.Series:
    r = resumen_diario(extremos)
    return r.set_index("fecha")["pleamar_max_m"].dropna().astype(float)


# ---------------------------------------------------------------------- tabla zona × día
def construir_tabla(
    zonas: pd.DataFrame, eventos: pd.DataFrame, lluvia: pd.Series, marea: pd.Series
) -> pd.DataFrame:
    """Una fila por zona y día con lluvia (del día y 3 previos) y marea conocidas."""
    if zonas.empty:
        return pd.DataFrame()
    dias = sorted(set(lluvia.index) & set(marea.index))
    lluvia_d = lluvia.to_dict()
    filas_dia = []
    for d in dias:
        previos = [lluvia_d.get(d - timedelta(days=k)) for k in (1, 2, 3)]
        if any(v is None or (isinstance(v, float) and math.isnan(v)) for v in previos):
            continue  # sin lluvia antecedente completa: no se rellena
        filas_dia.append((d, lluvia_d[d], sum(previos), float(marea[d])))
    if not filas_dia:
        return pd.DataFrame()
    D = np.array([np.datetime64(f[0], "D") for f in filas_dia])
    Z = zonas.zona.to_numpy()
    nz, nd = len(Z), len(D)

    # Historial causal: días con reporte en la zona ANTES de cada día (sin mirar el futuro).
    ev = eventos.assign(d64=pd.to_datetime(eventos.dia).values.astype("datetime64[D]"))
    hist = np.zeros((nz, nd))
    y = np.zeros((nz, nd), dtype=np.int8)
    por_zona = {z: np.sort(g.d64.unique()) for z, g in ev.groupby("zona")}
    for i, z in enumerate(Z):
        dz = por_zona.get(z, np.array([], dtype="datetime64[D]"))
        hist[i] = np.searchsorted(dz, D, side="left")
        y[i] = np.isin(D, dz)
    ciudad = np.sort(ev.d64.unique())
    esfuerzo = np.searchsorted(ciudad, D, side="left") - np.searchsorted(
        ciudad, D - np.timedelta64(365, "D"), side="left"
    )

    lluvia_a = np.array([f[1] for f in filas_dia])
    previa_a = np.array([f[2] for f in filas_dia])
    marea_a = np.array([f[3] for f in filas_dia])
    tabla = pd.DataFrame(
        {
            "zona": np.repeat(Z, nd),
            "dia": np.tile(D, nz),
            "lluvia_mm": np.tile(lluvia_a, nz),
            "lluvia_previa_mm": np.tile(previa_a, nz),
            "pleamar_m": np.tile(marea_a, nz),
            "historial": np.log1p(hist.ravel()),
            "esfuerzo": np.log1p(np.tile(esfuerzo, nz)),
            "y": y.ravel(),
        }
    )
    return _derivadas(tabla)


def _derivadas(t: pd.DataFrame) -> pd.DataFrame:
    t["log_lluvia"] = np.log1p(t["lluvia_mm"])
    t["log_previa"] = np.log1p(t["lluvia_previa_mm"])
    t["lluvia_x_marea"] = t["log_lluvia"] * t["pleamar_m"]
    return t


# ---------------------------------------------------------------------- ajuste y validación
def _modelo():
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    return make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=2000))


def _ajustar(tabla: pd.DataFrame, variables: list[str]):
    m = _modelo()
    m.fit(tabla[variables].to_numpy(), tabla["y"].to_numpy())
    return m


def validar(tabla: pd.DataFrame, corte: date = CORTE_POR_DEFECTO) -> dict:
    """Ajusta cada variante con días ≤ corte y evalúa con TODOS los días posteriores."""
    corte64 = np.datetime64(corte, "D")
    ajuste, prueba = tabla[tabla.dia <= corte64], tabla[tabla.dia > corte64]
    resultado = {
        "corte": corte.isoformat(),
        "dias_ajuste": int(ajuste.dia.nunique()),
        "dias_evaluacion": int(prueba.dia.nunique()),
        "zonas": int(tabla.zona.nunique()),
        "positivos_ajuste": int(ajuste.y.sum()),
        "positivos_evaluacion": int(prueba.y.sum()),
        "dias_con_reporte_evaluacion": int(prueba.groupby("dia").y.max().sum()),
        "variantes": {},
    }
    if ajuste.y.sum() < 10 or prueba.y.sum() < 10:
        resultado["conclusion"] = (
            "Datos insuficientes para validar (menos de 10 zona-días reportados en el ajuste o en "
            "la evaluación). No se publica ningún pronóstico."
        )
        return resultado
    tasa = float(ajuste.y.mean())
    resultado["brier_referencia"] = val.brier(prueba.y, np.full(len(prueba), tasa))
    for nombre, variables in VARIANTES.items():
        m = _ajustar(ajuste, variables)
        p = m.predict_proba(prueba[variables].to_numpy())[:, 1]
        t = prueba[["zona", "dia", "y"]].assign(p=p)
        por_dia = t.groupby("dia").agg(
            y_dia=("y", "max"),
            n_reportadas=("y", "sum"),
            esperadas=("p", "sum"),
            p_dia=("p", lambda s: 1 - float(np.prod(1 - s.to_numpy()))),
        )
        e10, p10 = val.exhaustividad_y_precision_en_k(t, "p", 10)
        e20, p20 = val.exhaustividad_y_precision_en_k(t, "p", 20)
        con_reporte = por_dia[por_dia.y_dia == 1]
        resultado["variantes"][nombre] = {
            "variables": variables,
            "brier": val.brier(t.y, t.p),
            "auc_zona_dia": val.auc(t.y, t.p),
            "auc_dia": val.auc(por_dia.y_dia, por_dia.p_dia),
            "spearman_gravedad": val.spearman(con_reporte.esperadas, con_reporte.n_reportadas),
            "exhaustividad_10": e10,
            "precision_10": p10,
            "exhaustividad_20": e20,
            "precision_20": p20,
        }
        if nombre == "completo":
            resultado["calibracion"] = val.calibracion(t.y, t.p)
    resultado["conclusion"] = conclusion(resultado)
    return resultado


def conclusion(r: dict) -> str:
    v = r["variantes"]
    c, a = v["completo"], v["historial"]
    partes = []
    mejor_dia = max(v, key=lambda k: v[k]["auc_dia"] or 0)
    partes.append(
        f"Para distinguir qué días habrá reportes, la mejor variante es «{mejor_dia}» "
        f"(AUC por día {v[mejor_dia]['auc_dia']:.2f}; completo {c['auc_dia']:.2f}, solo historial "
        f"{a['auc_dia']:.2f}, solo lluvia {v['solo_lluvia']['auc_dia']:.2f}, solo marea "
        f"{v['solo_marea']['auc_dia']:.2f})."
    )
    if (c["exhaustividad_10"] or 0) > (a["exhaustividad_10"] or 0) + 0.02:
        partes.append(
            f"Para ordenar las zonas, el modelo completo supera a la frecuencia histórica "
            f"(exhaustividad@10 {c['exhaustividad_10']:.2f} frente a {a['exhaustividad_10']:.2f})."
        )
    else:
        partes.append(
            f"Para ordenar las zonas, el modelo completo NO supera a la frecuencia histórica "
            f"(exhaustividad@10 {c['exhaustividad_10']:.2f} frente a "
            f"{a['exhaustividad_10']:.2f}): dentro de un mismo día, la lista la decide el "
            "historial de cada zona, no la lluvia ni la marea (que son iguales para toda la ciudad "
            "en estos datos)."
        )
    if r.get("brier_referencia") is not None:
        mejora = "mejora" if c["brier"] < r["brier_referencia"] else "no mejora"
        partes.append(
            f"El puntaje de Brier del modelo completo ({c['brier']:.3e}) {mejora} el de una "
            f"tasa constante ({r['brier_referencia']:.3e})."
        )
    azar = 10 / max(r["zonas"], 1)
    partes.append(
        f"Referencia: elegir 10 zonas al azar entre {r['zonas']} daría una exhaustividad@10 "
        f"de ≈{azar:.2f}."
    )
    return " ".join(partes)


# ---------------------------------------------------------------------- ¿importa la marea?
def efecto_marea(tabla: pd.DataFrame, umbrales_lluvia=(10, 20, 40)) -> dict:
    """A escala de día: ¿la pleamar se asocia con días con reportes, descontada la lluvia?

    Regresión logística por día (algún reporte en la ciudad) con lluvia del día, lluvia previa,
    esfuerzo de reporte y pleamar; y tabla «a de b días» por lluvia y pleamar alta/baja.
    """
    import statsmodels.api as sm

    d = tabla.groupby("dia").agg(
        y=("y", "max"), lluvia=("lluvia_mm", "first"), previa=("lluvia_previa_mm", "first"),
        marea=("pleamar_m", "first"), esfuerzo=("esfuerzo", "first"),
    )  # fmt: skip
    X = pd.DataFrame(
        {"log_lluvia": np.log1p(d.lluvia), "log_previa": np.log1p(d.previa),
         "esfuerzo": d.esfuerzo, "pleamar_m": d.marea}
    )  # fmt: skip
    m = sm.Logit(d.y, sm.add_constant(X)).fit(disp=0)
    ic = m.conf_int().loc["pleamar_m"]
    corte = float(d.marea.quantile(0.75))
    tabla_freq = []
    for u in umbrales_lluvia:
        s = d[d.lluvia >= u]
        for alta in (False, True):
            g = s[(s.marea >= corte) == alta]
            li, ls = val.wilson(int(g.y.sum()), len(g))
            tabla_freq.append({"lluvia_min_mm": u, "pleamar_alta": alta, "a": int(g.y.sum()),
                               "b": len(g), "ic_inf": li, "ic_sup": ls})  # fmt: skip
    return {
        "coef_pleamar_por_m": float(m.params["pleamar_m"]),
        "ic95": [float(ic[0]), float(ic[1])],
        "p": float(m.pvalues["pleamar_m"]),
        "coef_log_lluvia": float(m.params["log_lluvia"]),
        "p_lluvia": float(m.pvalues["log_lluvia"]),
        "umbral_pleamar_alta_m": corte,
        "frecuencias": tabla_freq,
        "dias": int(len(d)),
        "dias_con_reporte": int(d.y.sum()),
    }


# ---------------------------------------------------------------------- pronóstico
@dataclass
class ModeloPronostico:
    modelo: object
    variables: list[str]
    zonas: pd.DataFrame
    eventos: pd.DataFrame
    tabla_historica: pd.DataFrame  # para frecuencias condicionadas
    mediana_previa_mm: float
    fecha_ajuste: str
    validacion: dict = field(default_factory=dict)

    def guardar(self, ruta: Path = RUTA_MODELO) -> None:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_bytes(pickle.dumps(self))

    @staticmethod
    def cargar(ruta: Path = RUTA_MODELO) -> ModeloPronostico | None:
        # Archivo local generado por scripts/entrenar_pronostico.py (no viene de terceros).
        return pickle.loads(ruta.read_bytes()) if ruta.exists() else None  # noqa: S301


def ajustar_final(tabla: pd.DataFrame, zonas, eventos, validacion: dict) -> ModeloPronostico:
    variables = VARIANTES["completo"]
    resumen = tabla.groupby("dia").agg(lluvia_mm=("lluvia_mm", "first"),
                                       pleamar_m=("pleamar_m", "first"))  # fmt: skip
    historico = tabla[["zona", "dia", "y"]].merge(resumen, left_on="dia", right_index=True)
    return ModeloPronostico(
        modelo=_ajustar(tabla, variables),
        variables=variables,
        zonas=zonas,
        eventos=eventos,
        tabla_historica=historico,
        mediana_previa_mm=float(tabla.groupby("dia").lluvia_previa_mm.first().median()),
        fecha_ajuste=date.today().isoformat(),
        validacion=validacion,
    )


UMBRALES_LLUVIA_MM = (5, 10, 20, 40)


def frecuencia_condicionada(
    historico: pd.DataFrame, lluvia_mm: float, pleamar_m: float
) -> tuple[str, pd.DataFrame]:
    """Por zona: «a de b días» con lluvia ≥ umbral y pleamar ≥ umbral (y su intervalo).

    El umbral de lluvia es el mayor de UMBRALES_LLUVIA_MM que no supera la lluvia pronosticada; el
    de marea, la pleamar prevista redondeada hacia abajo a 0,1 m.
    """
    u_ll = max([u for u in UMBRALES_LLUVIA_MM if u <= lluvia_mm], default=0)
    u_ma = math.floor(pleamar_m * 10) / 10
    dias = historico.drop_duplicates("dia")
    cond = dias[(dias.lluvia_mm >= u_ll) & (dias.pleamar_m >= u_ma)].dia
    b = len(cond)
    texto = f"días con lluvia ≥ {u_ll} mm (IMERG, media de Guayaquil) y pleamar ≥ {u_ma:.1f} m"
    a = historico[historico.dia.isin(cond)].groupby("zona").y.sum()
    a = a.reindex(historico.zona.unique(), fill_value=0)  # todas las zonas, aunque b sea 0
    filas = []
    for zona, n in a.items():
        li, ls = val.wilson(int(n), b)
        filas.append({"zona": zona, "a": int(n), "b": b, "ic_inf": li, "ic_sup": ls})
    return texto, pd.DataFrame(filas, columns=["zona", "a", "b", "ic_inf", "ic_sup"])


def pronosticar(
    m: ModeloPronostico,
    fecha: date,
    lluvia_mm: float,
    pleamar_m: float,
    lluvia_previa_mm: float | None = None,
    n: int = 20,
) -> dict:
    """Lista priorizada de zonas para `fecha`. Devuelve también los avisos de los supuestos."""
    avisos = []
    if lluvia_previa_mm is None:
        lluvia_previa_mm = m.mediana_previa_mm
        avisos.append(
            f"Lluvia de los 3 días previos desconocida: se usó la mediana histórica "
            f"({lluvia_previa_mm:.1f} mm)."
        )
    d64 = np.datetime64(fecha, "D")
    ev = m.eventos.assign(d64=pd.to_datetime(m.eventos.dia).values.astype("datetime64[D]"))
    hist = ev[ev.d64 < d64].groupby("zona").d64.nunique()
    ciudad = ev[(ev.d64 < d64) & (ev.d64 >= d64 - np.timedelta64(365, "D"))].d64.nunique()
    t = pd.DataFrame(
        {
            "zona": m.zonas.zona,
            "historial": np.log1p(m.zonas.zona.map(hist).fillna(0).to_numpy()),
            "esfuerzo": np.log1p(ciudad),
            "lluvia_mm": lluvia_mm,
            "lluvia_previa_mm": lluvia_previa_mm,
            "pleamar_m": pleamar_m,
        }
    )
    t = _derivadas(t)
    t["p"] = m.modelo.predict_proba(t[m.variables].to_numpy())[:, 1]
    texto, freq = frecuencia_condicionada(m.tabla_historica, lluvia_mm, pleamar_m)
    t = t.merge(m.zonas[["zona", "nombre", "lon", "lat", "n_dias"]], on="zona").merge(
        freq, on="zona", how="left"
    )
    t = t.sort_values(["p", "n_dias"], ascending=False).reset_index(drop=True)
    t["orden"] = np.arange(1, len(t) + 1)
    return {
        "fecha": fecha.isoformat(),
        "condiciones": {
            "lluvia_mm": lluvia_mm,
            "lluvia_previa_mm": lluvia_previa_mm,
            "pleamar_m": pleamar_m,
        },  # fmt: skip
        "zonas_esperadas": round(float(t.p.sum()), 1),  # aproximación de gravedad (interno)
        "condicion_frecuencia": texto,
        "lista": t.head(n),
        "avisos": avisos,
        "etiqueta": ETIQUETA,
    }
