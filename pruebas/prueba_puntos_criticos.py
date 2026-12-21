from shapely.geometry import Point

from guayaquil_resiliente.geografia.puntos_criticos import agrupar


def prueba_agrupa_cercanos_y_cuenta_dias(crear_evento, ayer):
    from datetime import timedelta

    regs = [
        crear_evento(
            geometria=Point(620000, 9760000), precision_m=50, tipo_ubicacion="interseccion"
        ),
        crear_evento(
            geometria=Point(620100, 9760000), precision_m=50, tipo_ubicacion="interseccion"
        ),
        crear_evento(
            geometria=Point(620150, 9760000),
            precision_m=50,
            tipo_ubicacion="interseccion",
            fecha_hora_corte=ayer - timedelta(days=3),
        ),
        crear_evento(
            geometria=Point(630000, 9770000), precision_m=50, tipo_ubicacion="interseccion"
        ),
        crear_evento(geometria=Point(625000, 9765000), precision_m=1500),  # sector: área aparte
        crear_evento(
            geometria=None, tipo_ubicacion=None, precision_m=None, metodo_geocodificacion=None
        ),
    ]
    puntos = agrupar(regs)
    assert len(puntos) == 3
    principal = puntos[0]
    assert principal.id_punto == "P0001"
    assert len(principal.registros) == 3
    assert principal.n_eventos == 2  # dos días distintos
    assert principal.precision_m >= 50
    areas = [p for p in puntos if p.es_area]
    assert len(areas) == 1 and areas[0].precision_m == 1500
