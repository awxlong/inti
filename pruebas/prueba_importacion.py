import json
from datetime import date

import pytest
import yaml
from shapely.geometry import Point

from guayaquil_resiliente.esquemas import ResolucionTemporal, TipoFuente
from guayaquil_resiliente.inventario.geocodificacion import Geocodificador
from guayaquil_resiliente.inventario.importacion import (
    depurar_direccion,
    generalizar,
    importar_eventos_segura,
    importar_fuentes_eventos,
)


@pytest.mark.parametrize(
    "entrada, salida",
    [
        ("COOP FICTICIA MZ 109 SL 9", "COOP FICTICIA"),
        ("BARRIO FICTICIO 2 MANZANA 2342 SOLAR 1", "BARRIO FICTICIO 2"),
        ("SECTOR FICTICIO MZ. 19 SOLAR 15, POR LA IGLESIA", "SECTOR FICTICIO, POR LA IGLESIA"),
        ("FICTICIO MZ. 41 SOLARES 6 AL 11", "FICTICIO"),
        ("ETAPA 1 MZ. 5205 Y 5206", "ETAPA 1"),
        ("KM 22 VIA FICTICIA, SECTOR BALSAMO", "KM 22 VIA FICTICIA, SECTOR BALSAMO"),
        ("VILLA 3 CASA 12 CALLE FICTICIA", "CALLE FICTICIA"),
    ],
)
def prueba_depurar_direccion_quita_viviendas(entrada, salida):
    assert depurar_direccion(entrada) == salida


def prueba_generalizar_a_celda_de_200m():
    p = generalizar(620_037.0, 9_760_123.0)
    assert (p.x, p.y) == (620_100.0, 9_760_100.0)
    assert Point(620_037.0, 9_760_123.0).distance(p) <= 200 * 2**0.5 / 2


def _esrijson(tmp_path, entidades):
    ruta = tmp_path / "capa.esrijson"
    ruta.write_text(json.dumps({"spatialReference": {"wkid": 32717}, "features": entidades}))
    return ruta


def prueba_importar_segura_solo_dia_y_privacidad(tmp_path):
    ruta = _esrijson(
        tmp_path,
        [
            {
                "attributes": {
                    "OBJECTID": 1,
                    "FECHA": 1771909200000,
                    "CAUSA": "LLUVIAS",
                    "DIRECCION": "COOP FICTICIA MZ 109 SL 9",
                    "PARROQUIA": "FICTICIA",
                    "created_user": "x",
                },
                "geometry": {"x": 620037.0, "y": 9760123.0},
            },
            {
                "attributes": {"OBJECTID": 2, "FECHA": None},
                "geometry": {"x": 620000.0, "y": 9760000.0},
            },
        ],
    )
    regs, avisos = importar_eventos_segura(
        ruta, "https://servidor.invalid/capa/4", date(2026, 12, 20)
    )
    assert len(regs) == 1 and len(avisos) == 1
    r = regs[0]
    assert r.resolucion_temporal is ResolucionTemporal.DIA
    assert (r.fecha_hora_corte.hour, r.fecha_hora_corte.minute) == (0, 0)
    assert r.fecha_hora_corte.date() == date(2026, 2, 24)
    assert "MZ" not in r.toponimo_original and "FICTICIA" in r.toponimo_original
    assert r.precision_m == 200 and (r.geometria.x, r.geometria.y) == (620_100.0, 9_760_100.0)
    assert r.tipo_fuente is TipoFuente.CAPA_OFICIAL_PUBLICA
    assert not r.revisado_por_persona
    # reimportar no duplica: el identificador es determinista
    regs2, _ = importar_eventos_segura(ruta, "https://servidor.invalid/capa/4", date(2026, 12, 19))
    assert regs2[0].id_registro == r.id_registro


def prueba_importar_fuentes_solo_ubica_exactos(tmp_path, datos_ficticios):
    geo = Geocodificador.desde_yaml(datos_ficticios / "toponimos_ficticios.yaml")
    fuentes = {
        "fuentes": [
            {
                "id": "prueba",
                "url": "https://ejemplo.invalid/nota",
                "tipo_fuente": "prensa",
                "fecha_consulta": "2026-12-20",
                "reportes": [
                    {
                        "institucion": "SEGURA EP",
                        "fecha_hora_corte": "2026-12-16T06:00:00-05:00",
                        "resolucion_temporal": "hora",
                        "causa_mencionada": "lluvia",
                        "lugares": [
                            "Sector Ficticio Alfa",
                            "Sector Fictisio Alfa",
                            "Lugar Inexistente",
                        ],
                    },
                    {
                        "institucion": "Medio (sin institución)",
                        "importar": False,
                        "fecha_hora_corte": "2026-12-16T07:00:00-05:00",
                        "lugares": ["Monte Inventado"],
                    },
                ],
            }
        ]
    }
    ruta = tmp_path / "fuentes.yaml"
    ruta.write_text(yaml.safe_dump(fuentes, allow_unicode=True), "utf-8")
    regs, avisos = importar_fuentes_eventos(ruta, geo)
    assert len(regs) == 3
    por = {r.toponimo_original: r for r in regs}
    assert por["Sector Ficticio Alfa"].geometria is not None
    assert por["Sector Fictisio Alfa"].geometria is None  # difuso: no se aplica
    assert "Candidatos" in por["Sector Fictisio Alfa"].notas
    assert por["Lugar Inexistente"].geometria is None
    assert all(not r.revisado_por_persona for r in regs)
    assert any("omitido" in a for a in avisos)
