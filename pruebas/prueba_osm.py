from guayaquil_resiliente.esquemas import TipoUbicacion
from guayaquil_resiliente.ingesta.osm import consulta_overpass, toponimos_desde_overpass
from guayaquil_resiliente.inventario.geocodificacion import Geocodificador


def _via(id_, nombre, coords, **extra):
    return {
        "type": "way",
        "id": id_,
        "tags": {"name": nombre, "highway": "residential", **extra},
        "geometry": [{"lat": la, "lon": lo} for la, lo in coords],
    }


def prueba_consulta_acotada_y_sin_scraping():
    q = consulta_overpass()
    assert q.startswith("[out:json]") and '"highway"' in q and "out tags geom" in q


def prueba_une_tramos_de_la_misma_calle_y_separa_homonimos_lejanos():
    datos = {
        "elements": [
            _via(1, "Calle Ficticia", [(-2.150, -79.900), (-2.150, -79.899)]),
            _via(2, "Calle Ficticia", [(-2.150, -79.899), (-2.150, -79.898)], alt_name="Calle 99"),
            _via(3, "Calle Ficticia", [(-2.250, -79.900), (-2.250, -79.899)]),  # a ~11 km
            {
                "type": "node",
                "id": 4,
                "lat": -2.16,
                "lon": -79.91,
                "tags": {"name": "Barrio Ficticio", "place": "neighbourhood"},
            },
        ]
    }
    t = toponimos_desde_overpass(datos, "osm_prueba")
    vias = [x for x in t if x.tipo_ubicacion is TipoUbicacion.TRAMO_VIA]
    lugares = [x for x in t if x.tipo_ubicacion is TipoUbicacion.SECTOR]
    assert len(vias) == 2
    assert any("Calle 99" in v.alias for v in vias)
    assert len(lugares) == 1 and lugares[0].precision_m == 750
    r = Geocodificador(t).geocodificar("Calle Ficticia")
    assert r.estado == "ambiguo"  # dos calles homónimas lejanas: decide una persona
