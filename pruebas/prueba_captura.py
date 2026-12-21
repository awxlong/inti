"""Lógica de la herramienta de captura (sin interfaz Streamlit)."""

from datetime import datetime, time, timedelta

import pytest

from guayaquil_resiliente.aplicacion.captura import (
    OPCION_DESCONOCIDA,
    OPCION_MANUAL,
    Boletin,
    Decision,
    construir_registro,
    modo_demostracion,
    separar_lugares,
)
from guayaquil_resiliente.configuracion import ZONA_HORARIA
from guayaquil_resiliente.esquemas import ErrorValidacion, TipoUbicacion
from guayaquil_resiliente.inventario.geocodificacion import Geocodificador


@pytest.fixture
def geo(datos_ficticios):
    return Geocodificador.desde_yaml(datos_ficticios / "toponimos_ficticios.yaml")


@pytest.fixture
def boletin():
    ayer = datetime.now(ZONA_HORARIA).date() - timedelta(days=1)
    return Boletin(
        ayer,
        time(14, 30),
        "SEGURA EP",
        "boletin_oficial",
        "https://ejemplo.invalid/boletin/7",
        datetime.now(ZONA_HORARIA).date(),
    )


def prueba_separar_lugares_quita_vinetas_y_duplicados():
    texto = "- Sector Ficticio Alfa\n• Monte Inventado.\n\nsector ficticio alfa\n  "
    assert separar_lugares(texto) == ["Sector Ficticio Alfa", "Monte Inventado"]


def prueba_hora_de_corte_queda_en_hora_de_guayaquil(boletin):
    assert boletin.fecha_hora_corte.utcoffset() == timedelta(hours=-5)
    assert boletin.fecha_hora_corte.hour == 14


def prueba_registro_desde_candidato_exacto(geo, boletin):
    r = geo.geocodificar("Sector Ficticio Alfa")
    reg = construir_registro(boletin, Decision(r.toponimo_original, "0", True, r))
    assert reg.publicable
    assert reg.precision_m == 800
    assert reg.id_boletin == boletin.id_boletin


def prueba_registro_desconocido_no_es_publicable(geo, boletin):
    r = geo.geocodificar("Lugar Inexistente")
    reg = construir_registro(boletin, Decision(r.toponimo_original, OPCION_DESCONOCIDA, True, r))
    assert reg.geometria is None and not reg.publicable


def prueba_eleccion_en_ambiguo_queda_marcada(geo, boletin):
    r = geo.geocodificar("Barrio Ficticio Duplicado")
    reg = construir_registro(boletin, Decision(r.toponimo_original, "1", True, r))
    assert reg.metodo_geocodificacion == "diccionario+eleccion_manual"


def prueba_coordenadas_manuales_se_reproyectan(boletin):
    d = Decision(
        "Esquina sin nombre",
        OPCION_MANUAL,
        True,
        latitud=-2.19,
        longitud=-79.882,
        precision_manual_m=100,
        tipo_manual=TipoUbicacion.INTERSECCION,
    )
    reg = construir_registro(boletin, d)
    assert reg.metodo_geocodificacion == "manual"
    assert 620_000 < reg.geometria.x < 630_000


def prueba_coordenadas_manuales_incompletas_fallan(boletin):
    with pytest.raises(ValueError, match="coordenadas"):
        construir_registro(boletin, Decision("X", OPCION_MANUAL, True))


def prueba_notas_con_telefono_se_rechazan(geo, boletin):
    r = geo.geocodificar("Sector Ficticio Alfa")
    with pytest.raises(ErrorValidacion, match="datos personales"):
        construir_registro(
            boletin, Decision(r.toponimo_original, "0", True, r, notas="llamar al 0987654321")
        )


def prueba_modo_demostracion_sin_diccionario(tmp_path):
    assert modo_demostracion(tmp_path / "no_existe.yaml")
