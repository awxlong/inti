from datetime import timedelta

import pandas as pd
import pytest

from guayaquil_resiliente.analisis.variables_marea import (
    percentil_pleamar,
    pleamares_altas,
    resumen_diario,
)
from guayaquil_resiliente.ingesta.inocar import (
    ErrorINOCAR,
    a_dataframe,
    analizar_respuesta,
    deduplicar,
)


@pytest.fixture
def html(datos_ficticios):
    return (datos_ficticios / "inocar_respuesta.html").read_text("utf-8")


def prueba_analiza_pleamares_y_bajamares(html):
    e = analizar_respuesta(html)
    assert len(e) == 8
    assert e[0].tipo == "pleamar" and e[0].altura_m == 4.10
    assert e[1].tipo == "bajamar"
    assert e[0].fecha_hora.utcoffset() == timedelta(hours=-5)
    assert e[0].naturaleza == "prediccion_astronomica"
    assert e[0].datum == "no indicado por la fuente"


def prueba_sin_datos_devuelve_lista_vacia():
    html = "<h4>Atenci&oacute;n: no existen datos para la fecha seleccionada.</h4>"
    assert analizar_respuesta(html) == []


def prueba_formato_inesperado_falla():
    with pytest.raises(ErrorINOCAR):
        analizar_respuesta("<table><tr><td>algo</td></tr></table>")


def prueba_altura_imposible_falla(html):
    with pytest.raises(ErrorINOCAR, match="imposible"):
        analizar_respuesta(html.replace("4.10 P", "40.10 P"))


def prueba_deduplicar_respuestas_solapadas(html):
    e = analizar_respuesta(html)
    assert len(deduplicar(e + e)) == 8


def prueba_resumen_diario_y_pleamares_altas(html):
    df = a_dataframe(analizar_respuesta(html))
    r = resumen_diario(df)
    assert list(r.pleamar_max_m) == [4.10, 4.30]
    assert list(r.hora_pleamar_max) == ["01:00", "02:00"]
    assert r.rango_m.iloc[1] == pytest.approx(3.5)
    dias = sorted(r.fecha)
    altas = pleamares_altas(df, dias[0], dias[1], 4.1)
    assert list(altas.altura_m) == [4.10, 4.30]
    assert 4.0 < percentil_pleamar(df, 0.5) < 4.2


def prueba_dia_con_icono_de_luna_no_se_pierde(html):
    """Error corregido: los días con cambio de fase lunar no tienen colspan y se omitían."""
    e = analizar_respuesta(html)
    assert {x.fecha_hora.day for x in e} == {1, 2}
    assert {x.fase_lunar for x in e if x.fecha_hora.day == 2} == {"luna llena"}
    assert {x.fase_lunar for x in e if x.fecha_hora.day == 1} == {None}


def prueba_dias_desde_sicigia(html):
    from guayaquil_resiliente.analisis.variables_marea import dias_desde_sicigia

    r = resumen_diario(a_dataframe(analizar_respuesta(html)))
    assert pd.isna(r.fase_lunar.iloc[0]) and r.fase_lunar.iloc[1] == "luna llena"
    assert list(dias_desde_sicigia(r)) == [1.0, 0.0]
