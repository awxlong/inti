import pytest
from shapely.geometry import Point

from guayaquil_resiliente.geografia.reproyeccion import a_analisis, a_web, lonlat_a_analisis


def prueba_punto_de_guayaquil_cae_en_utm_17s():
    # Malecón Simón Bolívar, aproximadamente (-79.882, -2.19)
    x, y = lonlat_a_analisis(-79.882, -2.19)
    assert 620_000 < x < 630_000
    assert 9_755_000 < y < 9_760_000


def prueba_ida_y_vuelta_conserva_coordenadas():
    original = Point(-79.9, -2.15)
    vuelta = a_web(a_analisis(original))
    assert vuelta.distance(original) < 1e-7


def prueba_orden_xy_es_longitud_latitud():
    p = a_web(Point(620000.0, 9760000.0))
    assert -81 < p.x < -79  # longitud
    assert -3 < p.y < -1  # latitud


def prueba_coordenadas_fuera_de_rango_se_rechazan():
    with pytest.raises(ValueError):
        lonlat_a_analisis(-2.19, -179.0 - 100)
