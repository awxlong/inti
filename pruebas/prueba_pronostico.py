"""Pronóstico experimental con datos sintéticos (sin red)."""

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from guayaquil_resiliente.analisis import pronostico as pr
from guayaquil_resiliente.analisis import validacion as val

INICIO = date(2015, 1, 1)
N_DIAS = 2400
# 30 zonas de 1 km dentro de la caja de lluvia (centro de Guayaquil, EPSG:32717).
ZONAS = [f"{620 + i % 6}_{9757 + i // 6}" for i in range(30)]


def _sintetico(semilla=0):
    rng = np.random.default_rng(semilla)
    dias = [INICIO + timedelta(days=k) for k in range(N_DIAS)]
    lluvia = pd.Series(rng.gamma(0.4, 12, N_DIAS), index=dias)
    marea = pd.Series(3.6 + 0.6 * np.sin(np.arange(N_DIAS) * 2 * np.pi / 14.77), index=dias)
    propension = np.linspace(-1.5, 1.5, len(ZONAS))  # algunas zonas se anegan más
    eventos = []
    for k, d in enumerate(dias):
        logit = -9 + 1.6 * np.log1p(lluvia.iloc[k]) + 1.5 * (marea.iloc[k] - 3.6) + propension
        p = 1 / (1 + np.exp(-logit))
        for z in np.array(ZONAS)[rng.random(len(ZONAS)) < p]:
            eventos.append({"zona": z, "dia": d})
    zonas = pd.DataFrame(
        {
            "zona": ZONAS,
            "nombre": ZONAS,
            "lon": -79.9,
            "lat": -2.2,
            "n_dias": 1,
            "x": 0.0,
            "y": 0.0,
            "n_registros": 1,
        }
    )
    return zonas, pd.DataFrame(eventos), lluvia, marea


@pytest.fixture(scope="module")
def datos():
    zonas, eventos, lluvia, marea = _sintetico()
    tabla = pr.construir_tabla(zonas, eventos, lluvia, marea)
    return zonas, eventos, tabla


def prueba_historial_es_causal(datos):
    _, eventos, tabla = datos
    validos = eventos[eventos.dia >= INICIO + timedelta(days=3)]  # con lluvia previa completa
    primero = validos.sort_values("dia").drop_duplicates("zona").iloc[0]
    fila = tabla[(tabla.zona == primero.zona) & (tabla.dia == np.datetime64(primero.dia, "D"))]
    assert fila.y.item() == 1
    assert fila.historial.item() == 0  # el propio evento no cuenta como historial (sin fuga)


def prueba_sin_lluvia_previa_no_se_rellena():
    zonas, eventos, lluvia, marea = _sintetico()
    lluvia = lluvia.drop(lluvia.index[100])  # un día sin dato de lluvia
    t = pr.construir_tabla(zonas, eventos, lluvia, marea)
    faltante = lluvia.index[99] + timedelta(days=1)
    for k in range(0, 4):  # el día y los 3 siguientes quedan fuera
        assert np.datetime64(faltante + timedelta(days=k), "D") not in set(t.dia)


def prueba_validacion_temporal_y_lineas_base(datos):
    _, _, tabla = datos
    r = pr.validar(tabla, corte=INICIO + timedelta(days=1600))
    assert r["dias_ajuste"] > 0 and r["dias_evaluacion"] > 0
    v = r["variantes"]
    assert set(v) == {"historial", "solo_lluvia", "solo_marea", "completo"}
    # En estos datos la lluvia y la marea SÍ importan: el completo debe ganar por día.
    assert v["completo"]["auc_dia"] > v["historial"]["auc_dia"] + 0.1
    assert v["completo"]["spearman_gravedad"] > 0.3
    assert "conclusion" in r and "historial" in r["conclusion"]


def prueba_datos_insuficientes_no_validan():
    zonas, eventos, lluvia, marea = _sintetico()
    t = pr.construir_tabla(zonas, eventos.head(3), lluvia, marea)
    r = pr.validar(t, corte=INICIO + timedelta(days=1600))
    assert "insuficientes" in r["conclusion"] and not r["variantes"]


def prueba_pronostico_ordena_y_da_frecuencias(datos, tmp_path):
    zonas, eventos, tabla = datos
    m = pr.ajustar_final(tabla, zonas, eventos, {})
    m.guardar(tmp_path / "m.pkl")
    m = pr.ModeloPronostico.cargar(tmp_path / "m.pkl")
    seco = pr.pronosticar(m, date(2022, 1, 1), lluvia_mm=0.0, pleamar_m=3.0)
    humedo = pr.pronosticar(m, date(2022, 1, 1), lluvia_mm=60.0, pleamar_m=4.1)
    assert humedo["zonas_esperadas"] > seco["zonas_esperadas"]
    assert humedo["avisos"]  # lluvia previa desconocida → se avisa del supuesto
    lista = humedo["lista"]
    assert list(lista.orden[:3]) == [1, 2, 3]
    assert lista.p.is_monotonic_decreasing
    assert (lista.b > 0).all() and (lista.a <= lista.b).all()
    assert "lluvia ≥ 40 mm" in humedo["condicion_frecuencia"]
    assert "oficial" in humedo["etiqueta"]


def prueba_metricas():
    assert val.wilson(0, 0) == (None, None)
    li, ls = val.wilson(7, 9)
    assert 0.4 < li < 0.78 < ls < 0.97
    assert val.auc([0, 0, 1, 1], [0.1, 0.2, 0.3, 0.4]) == 1.0
    assert val.auc([1, 1], [0.1, 0.2]) is None
    t = pd.DataFrame(
        {
            "dia": [1, 1, 1, 2, 2],
            "zona": list("abcab"),
            "y": [1, 0, 1, 0, 0],
            "p": [0.9, 0.5, 0.1, 0.3, 0.2],
        }
    )
    assert val.exhaustividad_y_precision_en_k(t, "p", 1) == (0.5, 1.0)  # el día 2 no cuenta


def prueba_zonas_excluyen_fechas_inciertas_y_descartes(crear_evento):
    from shapely.geometry import Point

    from guayaquil_resiliente.geografia.reproyeccion import lonlat_a_analisis

    p = Point(*lonlat_a_analisis(-79.89, -2.19))
    ok = crear_evento(geometria=p, precision_m=200)
    incierta = crear_evento(geometria=p, precision_m=200, fecha_incierta=True)
    gruesa = crear_evento(geometria=p, precision_m=2000)
    descartado = crear_evento(
        geometria=p, precision_m=200, descartado=True, motivo_descarte="Duplicado de otro registro"
    )
    zonas, eventos = pr.zonas_y_eventos([ok, incierta, gruesa, descartado])
    assert len(zonas) == 1 and zonas.n_registros.item() == 1
    lejos = crear_evento(geometria=Point(*lonlat_a_analisis(-79.70, -2.99)), precision_m=200)
    assert pr.zonas_y_eventos([lejos])[0].empty  # fuera de la lluvia descargada (Tenguel)


def prueba_efecto_marea_detecta_marea_sintetica(datos):
    _, _, tabla = datos
    e = pr.efecto_marea(tabla)
    assert e["coef_pleamar_por_m"] > 0 and e["ic95"][0] > 0  # en los datos sintéticos sí importa
    assert {f["lluvia_min_mm"] for f in e["frecuencias"]} == {10, 20, 40}
    assert all(f["a"] <= f["b"] for f in e["frecuencias"])
