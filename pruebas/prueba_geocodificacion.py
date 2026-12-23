import pytest

from guayaquil_resiliente.esquemas import TipoUbicacion
from guayaquil_resiliente.inventario.geocodificacion import (
    EstadoGeocodificacion,
    Geocodificador,
    clave,
    normalizar,
    precision_de_geometria,
)


@pytest.fixture
def geo(datos_ficticios):
    return Geocodificador.desde_yaml(
        datos_ficticios / "toponimos_ficticios.yaml", datos_ficticios / "alias_ficticios.yaml"
    )


@pytest.mark.parametrize(
    "a, b",
    [
        ("Av. del Bombero", "avenida del bombero"),
        ("Cdla. Kennedy", "ciudadela kennedy"),
        ("Sauces VI", "sauces 6"),
        ("Nueve de Octubre", "9 de octubre"),
        ("Pre-Coop. Las Malvinas", "precooperativa las malvinas"),
        ("CHONGÓN", "chongon"),
        ("Guayacanes 4ta Etapa", "guayacanes 4 etapa"),
    ],
)
def prueba_normalizacion(a, b):
    assert normalizar(a) == normalizar(b)


def prueba_clave_quita_prefijos_genericos():
    assert clave("COOP. JACOBO BUCARAM") == clave("Jacobo Bucaram")
    assert clave("Sector Mucho Lote 1") == "mucho lote 1"


def prueba_etapa_es_generica():
    assert clave("Sauces VI Etapa") == clave("Sauces 6")


def _via(nombre, coords):
    from shapely.geometry import LineString

    from guayaquil_resiliente.inventario.geocodificacion import Toponimo

    return Toponimo(nombre, TipoUbicacion.TRAMO_VIA, LineString(coords), 1000, "ficticio")


def prueba_interseccion_con_nombres_incompletos_es_difusa():
    vias = [
        _via("Vía Ficticia Larga Primera", [(620000, 9760000), (620000, 9762000)]),
        _via("Vía Ficticia Otra Segunda", [(619000, 9761000), (621000, 9761000)]),
    ]
    r = Geocodificador(vias).geocodificar("Av. Ficticia Larga y Ficticia Otra")
    assert r.estado is EstadoGeocodificacion.DIFUSO
    assert r.metodo_geocodificacion == "diccionario_interseccion_parcial"
    assert r.tipo_ubicacion is TipoUbicacion.INTERSECCION


def prueba_cruce_en_t_con_hueco_de_digitalizacion():
    vias = [
        _via("Calle Ficticia Norte", [(620000, 9760000), (620000, 9761000)]),
        _via("Calle Ficticia Este", [(620010, 9760500), (621000, 9760500)]),  # a 10 m
    ]
    r = Geocodificador(vias).geocodificar("Calle Ficticia Norte y Calle Ficticia Este")
    assert r.tipo_ubicacion is TipoUbicacion.INTERSECCION
    assert (round(r.geometria.x), round(r.geometria.y)) == (620005, 9760500)


def prueba_vias_lejanas_no_se_cruzan_y_no_se_inventa_punto():
    vias = [
        _via("Calle Ficticia Norte", [(620000, 9760000), (620000, 9761000)]),
        _via("Calle Ficticia Lejana", [(625000, 9760500), (626000, 9760500)]),
    ]
    r = Geocodificador(vias).geocodificar("Calle Ficticia Norte y Calle Ficticia Lejana")
    assert r.estado is EstadoGeocodificacion.DESCONOCIDO
    assert r.geometria is None


def prueba_via_de_una_sola_palabra_no_se_completa():
    vias = [_via("Vía Ficticia Larga", [(620000, 9760000), (620000, 9762000)])]
    assert Geocodificador(vias)._buscar_via("Larga") == ([], False)


def prueba_coincidencia_exacta(geo):
    r = geo.geocodificar("Sector Ficticio Alfa")
    assert r.estado is EstadoGeocodificacion.EXACTO
    assert r.tipo_ubicacion is TipoUbicacion.SECTOR
    assert r.precision_m == 800
    assert r.metodo_geocodificacion == "diccionario"


def prueba_coincidencia_exacta_tolera_prefijos_y_romanos(geo):
    r = geo.geocodificar("Las Garzas Ficticias 6")
    assert r.estado is EstadoGeocodificacion.EXACTO


def prueba_alias_curado(geo):
    r = geo.geocodificar("Monte Inventadí")
    assert r.estado is EstadoGeocodificacion.EXACTO
    assert r.candidatos[0].toponimo.nombre == "Monte Inventado"


def prueba_coincidencia_difusa_requiere_confirmacion(geo):
    r = geo.geocodificar("Sector Fictisio Alfa")
    assert r.estado is EstadoGeocodificacion.DIFUSO
    assert r.metodo_geocodificacion == "diccionario_difuso"
    assert r.candidatos[0].toponimo.nombre == "Sector Ficticio Alfa"


def prueba_sin_coincidencia_es_desconocido_y_no_inventa_ubicacion(geo):
    r = geo.geocodificar("Lugar Que No Existe En Ninguna Parte")
    assert r.estado is EstadoGeocodificacion.DESCONOCIDO
    assert r.geometria is None
    assert r.precision_m is None
    assert r.tipo_ubicacion is None


def prueba_homonimos_son_ambiguos(geo):
    r = geo.geocodificar("Barrio Ficticio Duplicado")
    assert r.estado is EstadoGeocodificacion.AMBIGUO
    assert r.geometria is None
    assert len(r.candidatos) == 2


def prueba_interseccion_de_vias(geo):
    r = geo.geocodificar("Av. Ficticia Uno y Calle Ficticia 40")
    assert r.estado is EstadoGeocodificacion.EXACTO
    assert r.tipo_ubicacion is TipoUbicacion.INTERSECCION
    assert r.precision_m == 50
    assert (round(r.geometria.x), round(r.geometria.y)) == (620000, 9761000)


def prueba_interseccion_con_alias_de_via(geo):
    r = geo.geocodificar("Avenida 5 Ficticia y Calle Ficticia 40")
    assert r.tipo_ubicacion is TipoUbicacion.INTERSECCION


def prueba_tramo_de_via_tiene_precision_de_todo_el_tramo(geo):
    r = geo.geocodificar("Avenida Ficticia Uno")
    assert r.tipo_ubicacion is TipoUbicacion.TRAMO_VIA
    assert r.geometria.geom_type == "Point"
    assert r.precision_m >= 1000


def prueba_texto_vacio(geo):
    assert geo.geocodificar("   ").estado is EstadoGeocodificacion.DESCONOCIDO


def prueba_precision_redondea_hacia_arriba():
    from shapely.geometry import Point

    assert precision_de_geometria(Point(0, 0).buffer(120)) == 150
    assert precision_de_geometria(Point(0, 0)) == 50


def prueba_via_sin_palabra_de_tipo():
    vias = [_via("Pedro Ficticio Gilbert", [(620000, 9760000), (620000, 9762000)])]
    r = Geocodificador(vias).geocodificar("Av. Pedro Ficticio Gilbert")
    assert r.estado is EstadoGeocodificacion.EXACTO
    assert r.metodo_geocodificacion == "diccionario_via"


def prueba_tramo_entre_dos_calles():
    vias = [
        _via("Calle Ficticia Principal", [(620000, 9760000), (620000, 9762000)]),
        _via("Calle Ficticia Norte", [(619000, 9761200), (621000, 9761200)]),
        _via("Calle Ficticia Sur", [(619000, 9760800), (621000, 9760800)]),
    ]
    r = Geocodificador(vias).geocodificar(
        "Calle Ficticia Principal, entre Calle Ficticia Norte y Calle Ficticia Sur"
    )
    assert r.tipo_ubicacion is TipoUbicacion.TRAMO_VIA
    assert (round(r.geometria.x), round(r.geometria.y)) == (620000, 9761000)
    assert r.precision_m == 250  # 200 m de medio tramo + 50 m


def prueba_segmento_con_coma_queda_como_difuso(geo):
    r = geo.geocodificar("Junto al parque, Sector Ficticio Alfa")
    assert r.estado is EstadoGeocodificacion.DIFUSO
    assert r.metodo_geocodificacion.endswith("+segmento")
    assert r.toponimo_original == "Junto al parque, Sector Ficticio Alfa"


def prueba_duplicado_entre_fuentes_no_es_ambiguo():
    vias = [
        _via("Avenida Ficticia", [(620000, 9760000), (620000, 9762000)]),
        _via("Avenida Ficticia", [(620010, 9760000), (620010, 9762000)]),  # misma vía en OSM
    ]
    r = Geocodificador(vias).geocodificar("Avenida Ficticia")
    assert r.estado is EstadoGeocodificacion.EXACTO


def prueba_vias_que_no_se_cruzan_dan_candidato_pero_no_ubicacion():
    vias = [
        _via("Calle Ficticia Uno", [(620000, 9760000), (620000, 9761000)]),
        _via("Calle Ficticia Dos", [(620100, 9761200), (621000, 9761200)]),  # termina a 224 m
    ]
    r = Geocodificador(vias).geocodificar("Calle Ficticia Uno y Calle Ficticia Dos")
    assert r.estado is EstadoGeocodificacion.DESCONOCIDO
    assert r.geometria is None  # nunca se aplica sola
    assert len(r.candidatos) == 1 and "separadas 224 m" in r.candidatos[0].toponimo.nombre
    assert r.candidatos[0].precision_m == 200  # 224/2 + 50 → 200
