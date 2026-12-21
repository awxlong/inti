from shapely.geometry import LineString, Point

from guayaquil_resiliente.esquemas import TipoUbicacion
from guayaquil_resiliente.ingesta.municipio import CAPAS, nombre_valido, toponimos_desde_entidades


def _e(nombre, geom, **extra):
    return {"atributos": {"SECT_NOMEN": nombre, **extra}, "geometria": geom}


def prueba_capas_del_catalogo_coinciden_con_claude_md():
    assert set(CAPAS) == {4, 5, 7, 8, 9, 14, 20, 21, 46, 48, 55}


def prueba_valores_vacios_del_geoportal_se_ignoran():
    for vacio in [None, " ", "<Null>", "  "]:
        assert nombre_valido(vacio) is None
    assert nombre_valido("  COOP.  JACOBO   BUCARAM ") == "COOP. JACOBO BUCARAM"


def prueba_partes_cercanas_se_fusionan_y_homonimos_lejanos_no():
    capa = CAPAS[4]
    entidades = [
        _e("TARQUI", Point(620000, 9760000).buffer(500)),
        _e("TARQUI", Point(621050, 9760000).buffer(500)),  # a 50 m: misma parroquia partida
        _e("JACOBO BUCARAM", Point(610000, 9770000).buffer(200)),
        _e("COOP. JACOBO BUCARAM", Point(630000, 9750000).buffer(200)),  # homónimo lejano
        _e("<Null>", Point(615000, 9765000).buffer(200)),
    ]
    toponimos = toponimos_desde_entidades(entidades, capa, "prueba")
    nombres = sorted(t.nombre for t in toponimos)
    assert nombres.count("Tarqui") == 1
    assert len([n for n in nombres if "Jacobo" in n]) == 2
    tarqui = next(t for t in toponimos if t.nombre == "Tarqui")
    assert tarqui.tipo_ubicacion is TipoUbicacion.SECTOR
    assert tarqui.precision_m >= 1000  # cubre ambas partes
    assert tarqui.geometria.geom_type == "Point"


def prueba_vias_conservan_linea_y_alias():
    capa = CAPAS[20]
    entidades = [
        {
            "atributos": {"DENOMINACI": "BENJAMÍN ROSALES ASPIAZU", "NOMEN_ALFA": "AVENIDA 5 NE"},
            "geometria": LineString([(620000, 9760000), (621000, 9760000)]),
        }
    ]
    [via] = toponimos_desde_entidades(entidades, capa, "prueba")
    assert via.geometria.geom_type == "LineString"
    assert via.alias == ("Avenida 5 Ne",)


def prueba_titulo_conserva_numerales_romanos():
    from guayaquil_resiliente.ingesta.municipio import _titulo

    assert _titulo("SAUCES VI ETAPA") == "Sauces VI Etapa"
    assert _titulo("CDLA. DEL MAESTRO") == "Cdla. del Maestro"
    assert _titulo("VILLA ESPAÑA") == "Villa España"
