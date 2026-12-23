import pytest

from guayaquil_resiliente.aplicacion.pagina_revision import (
    Caso,
    clasificar,
    indice_sugerido,
    opciones_ubicacion,
    ubicacion_desde_texto,
)
from guayaquil_resiliente.inventario.revision import Evaluacion


def prueba_coordenadas_de_google_maps():
    u = ubicacion_desde_texto("-2.1894, -79.8891", 50, "interseccion")
    assert 600_000 < u["geometria"].x < 640_000 and 9_740_000 < u["geometria"].y < 9_780_000
    assert u["metodo_geocodificacion"] == "revision_humana:manual"


@pytest.mark.parametrize("texto", ["-79.8891, -2.1894", "40.4, -3.7", "cerca del parque", ""])
def prueba_coordenadas_invalidas(texto):
    with pytest.raises(ValueError):
        ubicacion_desde_texto(texto, 50, "sector")


def prueba_transcritos_del_mismo_lugar_se_agrupan(almacen, crear_evento, ayer):
    from datetime import timedelta

    a = crear_evento(revisado_por_persona=False, toponimo_original="Calle Ficticia y Otra")
    b = crear_evento(
        revisado_por_persona=False,
        toponimo_original="Calle Ficticia y Otra",
        fecha_hora_corte=ayer - timedelta(hours=5),
    )
    c = crear_evento(revisado_por_persona=False, toponimo_original="Sector Ficticio Alfa")
    sin_ev = crear_evento(revisado_por_persona=False, toponimo_original="Nuevo")
    almacen.guardar([a, b, c, sin_ev])
    dudas = [Evaluacion(x.id_registro) for x in (a, b)]
    for d in dudas:
        d.fallo("duda")
    almacen.guardar_evaluaciones([*dudas, Evaluacion(c.id_registro)])
    p = clasificar(almacen)
    assert [r.toponimo_original for r in p.lote] == ["Sector Ficticio Alfa"]
    assert len(p.casos) == 1 and len(p.casos[0].registros) == 2
    assert [r.toponimo_original for r in p.sin_evaluar] == ["Nuevo"]


def prueba_opciones_incluyen_actual_alternativas_manual_y_desconocida(crear_evento):
    caso = Caso(
        [crear_evento()],
        alternativas=[
            {
                "etiqueta": "Otra",
                "x": 620100.0,
                "y": 9760100.0,
                "precision_m": 300,
                "tipo_ubicacion": "sector",
                "metodo": "m",
            }
        ],
    )
    claves = [o["clave"] for o in opciones_ubicacion(caso)]
    assert claves == ["actual", "alt0", "manual", "desconocida"]


def prueba_sugerencia_preselecciona_pero_sin_ella_queda_la_actual(crear_evento):
    alt = {
        "etiqueta": "Otra",
        "x": 620100.0,
        "y": 9760100.0,
        "precision_m": 300,
        "tipo_ubicacion": "sector",
        "metodo": "m",
    }
    con = Caso([crear_evento()], alternativas=[alt], sugerencia={"opcion": "alt0", "razon": "r"})
    assert indice_sugerido(con, opciones_ubicacion(con)) == 1
    sin = Caso([crear_evento()], alternativas=[alt], sugerencia={"opcion": None, "razon": "r"})
    assert indice_sugerido(sin, opciones_ubicacion(sin)) == 0
