import json

import pytest
from shapely.geometry import Point, box

from guayaquil_resiliente.geografia.reproyeccion import a_web
from guayaquil_resiliente.inventario.importacion import (
    depurar_direccion,
    ids_segura_por_objeto,
    importar_eventos_segura,
)
from guayaquil_resiliente.inventario.revision import (
    ALTA,
    REVISAR,
    Evaluacion,
    evaluar_eventos_segura,
    evaluar_transcritos,
    verificar_privacidad,
)

# 1 de febrero de 2026, 00:00 en Guayaquil = 05:00 UTC
FECHA_MS = 1769922000000


def _entidad(
    oid,
    x,
    y,
    direccion="COOP FICTICIA",
    parroquia="FICTICIA NORTE",
    lat=None,
    lon=None,
    anio="2026",
    mes="FEBRERO",
    fecha=FECHA_MS,
):
    if lat is None:
        p = a_web(Point(x, y))
        lat, lon = p.y, p.x
    return {
        "attributes": {
            "OBJECTID": oid,
            "FECHA": fecha,
            "DIRECCION": direccion,
            "PARROQUIA": parroquia,
            "LATITUD": lat,
            "LONGITUD": lon,
            "AÑO": anio,
            "MES": mes,
            "CAUSA": "LLUVIAS",
        },
        "geometry": {"x": x, "y": y},
    }


@pytest.fixture
def parroquias():
    return {
        "FICTICIA NORTE": box(619000, 9761000, 622000, 9764000),
        "FICTICIA SUR": box(619000, 9755000, 622000, 9758000),
    }


def _evaluar(tmp_path, entidades, parroquias):
    ruta = tmp_path / "capa.esrijson"
    ruta.write_text(json.dumps({"spatialReference": {"wkid": 32717}, "features": entidades}))
    ids = ids_segura_por_objeto(ruta)
    return {e.id_registro: e for e in evaluar_eventos_segura(ruta, ids, parroquias)}, ids, ruta


def prueba_registro_coherente_es_alta(tmp_path, parroquias):
    ev, ids, _ = _evaluar(tmp_path, [_entidad(1, 620000, 9762000)], parroquias)
    e = ev[ids[1]]
    assert e.confianza == ALTA, e.motivos
    assert any("coinciden" in v for v in e.verificaciones)


def prueba_latlon_lejano_pide_revision_con_alternativa(tmp_path, parroquias):
    lejos = a_web(Point(620000, 9757000))  # 5 km al sur
    ev, ids, _ = _evaluar(
        tmp_path, [_entidad(1, 620000, 9762000, lat=lejos.y, lon=lejos.x)], parroquias
    )
    e = ev[ids[1]]
    assert e.confianza == REVISAR
    assert "dos ubicaciones" in e.motivos[0]
    assert e.alternativas and e.alternativas[0]["precision_m"] == 200
    # La geometría cae en su parroquia y LAT/LON en otra: se sugiere conservar la geometría.
    assert e.sugerencia["opcion"] == "actual"


def prueba_latlon_generico_repetido_no_pide_revision(tmp_path, parroquias):
    generico = a_web(Point(620500, 9763500))
    entidades = [
        _entidad(1, 620000, 9762000, "BARRIO UNO", lat=generico.y, lon=generico.x),
        _entidad(2, 621000, 9762500, "BARRIO DOS", lat=generico.y, lon=generico.x),
    ]
    ev, ids, _ = _evaluar(tmp_path, entidades, parroquias)
    assert all(e.confianza == ALTA for e in ev.values()), [e.motivos for e in ev.values()]
    assert any("genérica" in v for v in ev[ids[1]].verificaciones)


def prueba_discrepancia_moderada_amplia_la_precision(tmp_path, parroquias):
    cerca = a_web(Point(620000, 9762650))  # 650 m
    ruta = tmp_path / "capa.esrijson"
    ruta.write_text(
        json.dumps(
            {
                "spatialReference": {"wkid": 32717},
                "features": [_entidad(1, 620000, 9762000, lat=cerca.y, lon=cerca.x)],
            }
        )
    )
    from datetime import date

    regs, _ = importar_eventos_segura(ruta, "https://servidor.invalid/capa/4", date(2026, 12, 20))
    assert regs[0].precision_m == 700
    assert regs[0].metodo_geocodificacion.endswith("+discrepancia_latlon")


def prueba_parroquia_contradictoria(tmp_path, parroquias):
    ev, ids, _ = _evaluar(tmp_path, [_entidad(1, 620000, 9756000)], parroquias)  # cae en SUR
    assert "cae en FICTICIA SUR" in ev[ids[1]].motivos[0]


def prueba_fecha_contradictoria_con_anio(tmp_path, parroquias):
    ev, ids, _ = _evaluar(tmp_path, [_entidad(1, 620000, 9762000, anio="2021")], parroquias)
    assert any("AÑO = 2021" in m for m in ev[ids[1]].motivos)


def prueba_rural_lejos_del_resto(tmp_path, parroquias):
    entidades = [
        _entidad(i, 600000 + i * 100, 9700000, parroquia="RURAL FICTICIA") for i in range(1, 6)
    ]
    entidades.append(_entidad(9, 600000, 9760000, parroquia="RURAL FICTICIA"))  # 60 km
    ev, ids, _ = _evaluar(tmp_path, entidades, parroquias)
    assert ev[ids[9]].confianza == REVISAR
    assert ev[ids[1]].confianza == ALTA


@pytest.mark.parametrize(
    "texto, dudoso",
    [
        ("COOP. FICTICIA, FAMILIA PEREZ", True),
        ("COOP. FICTICIA (FAMILIA 1)", False),
        ("A 7 CUADRAS DE LA ESCUELA SAGRADA FAMILIA DE NAZARET", False),
        ("FRENTE A LA CASA DE LA SRA. FICTICIA", True),
        ("COOP. FICTICIA # 45", True),
    ],
)
def prueba_privacidad(texto, dudoso):
    ev = Evaluacion("x")
    verificar_privacidad(ev, [texto])
    assert (ev.confianza == REVISAR) is dudoso


@pytest.mark.parametrize(
    "entrada, salida",
    [
        ("COOP. FICTICIA BLOQUE 21, Mz.1729-Sl.31", "COOP. FICTICIA BLOQUE 21"),
        ("COOP. FICTICIA L6, Mz.1045-Sl.1,4,16,18", "COOP. FICTICIA L6"),
        ("COOP FICTICIA MZ: 659 SL 9.", "COOP FICTICIA"),
        ("BLOQUE 22 MZs. 1333 Y 1334", "BLOQUE 22"),
        (
            "COOP. FICTICIA MZ. E 54 SOLAR 19 ENTRANDO POR EL ASADERO",
            "COOP. FICTICIA ENTRANDO POR EL ASADERO",
        ),
        ("FICTICIO 1 MZ.3342 S.12", "FICTICIO 1"),
        ("SOCIO FICTICIO 1 Mz 2A V1", "SOCIO FICTICIO 1"),
        ("BLOQUE 1A, Mz.485-Sl.36,37,y38", "BLOQUE 1A"),
        ("BLOQUE 9-Mz. 6541, (UE FICTICIA)", "BLOQUE 9, (UE FICTICIA)"),
        ("REF A 5 CASAS DEL CUERPO DE BOMBEROS", "REF A 5 CASAS DEL CUERPO DE BOMBEROS"),
    ],
)
def prueba_depuracion_de_viviendas_reales(entrada, salida):
    """Error corregido: «Mz.1045-Sl.16» dejaba el número de solar («.16») en el texto."""
    assert depurar_direccion(entrada) == salida


def prueba_transcrito_sin_ubicacion_ofrece_candidatos(datos_ficticios, crear_evento):
    from guayaquil_resiliente.inventario.geocodificacion import Geocodificador

    geo = Geocodificador.desde_yaml(datos_ficticios / "toponimos_ficticios.yaml")
    sin = crear_evento(
        toponimo_original="Sector Fictisio Alfa",
        geometria=None,
        tipo_ubicacion=None,
        precision_m=None,
        metodo_geocodificacion=None,
    )
    exacto = crear_evento(precision_m=200)
    ev = {e.id_registro: e for e in evaluar_transcritos([sin, exacto], geo)}
    assert ev[sin.id_registro].confianza == REVISAR
    assert ev[sin.id_registro].alternativas
    assert ev[exacto.id_registro].confianza == ALTA, ev[exacto.id_registro].motivos


def prueba_latlon_copiado_de_otra_fila_sugiere_geometria(tmp_path, parroquias):
    # Las dos coordenadas caen en la misma parroquia, pero LAT/LON repite la geometría de
    # otra fila (error de copiar y pegar observado en la capa de SEGURA EP).
    copiado = a_web(Point(621500, 9763500))
    entidades = [
        _entidad(1, 619500, 9761500, "BARRIO UNO", lat=copiado.y, lon=copiado.x),
        _entidad(2, 621520, 9763500, "BARRIO DOS"),
    ]
    ev, ids, _ = _evaluar(tmp_path, entidades, parroquias)
    e = ev[ids[1]]
    assert e.confianza == REVISAR  # sigue pidiendo una persona
    assert e.sugerencia["opcion"] == "actual"
    assert "OBJECTID 2" in e.sugerencia["razon"]


def prueba_latlon_sin_copia_no_sugiere(tmp_path, parroquias):
    otro = a_web(Point(621500, 9763500))
    ev, ids, _ = _evaluar(
        tmp_path, [_entidad(1, 619500, 9761500, lat=otro.y, lon=otro.x)], parroquias
    )
    assert ev[ids[1]].sugerencia["opcion"] is None


def prueba_copia_se_busca_en_toda_la_capa(tmp_path, parroquias):
    # La fila de la que se copió el LAT/LON ya fue revisada (no está entre los pendientes).
    copiado = a_web(Point(621500, 9763500))
    entidades = [
        _entidad(1, 619500, 9761500, "BARRIO UNO", lat=copiado.y, lon=copiado.x),
        _entidad(2, 621520, 9763500, "BARRIO DOS"),
    ]
    ruta = tmp_path / "capa.esrijson"
    ruta.write_text(json.dumps({"spatialReference": {"wkid": 32717}, "features": entidades}))
    ids = ids_segura_por_objeto(ruta)
    [e] = evaluar_eventos_segura(ruta, {1: ids[1]}, parroquias)
    assert e.sugerencia["opcion"] == "actual"
