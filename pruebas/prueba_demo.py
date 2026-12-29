"""Demostración navegable de GitHub Pages (`aplicacion/exportar_demo.py`)."""

import pytest

from guayaquil_resiliente.aplicacion import exportar_demo as demo
from guayaquil_resiliente.aplicacion.exportar_sitio import CARPETA_SITIO


def prueba_todas_las_paginas_tienen_la_marca_de_navegacion():
    for nombre in demo.ARCHIVOS:
        if nombre.endswith(".html"):
            assert demo.MARCA_NAV in (CARPETA_SITIO / nombre).read_text("utf-8"), nombre


def prueba_los_archivos_de_la_demo_existen():
    for nombre in demo.ARCHIVOS:
        assert (CARPETA_SITIO / nombre).exists(), nombre


def prueba_insertar_marcas():
    html = f"<body>{demo.MARCA_AVISO}<nav>{demo.MARCA_NAV}</nav></body>"
    salida = demo.insertar_marcas(html, demo.NAV_DEMO, demo.AVISO_DEMO)
    assert demo.MARCA_NAV not in salida and demo.MARCA_AVISO not in salida
    assert "revision.html" in salida and "DEMOSTRACIÓN" in salida
    publico = demo.insertar_marcas(html, demo.NAV_PUBLICO)
    assert "demo/index.html" in publico and "DEMOSTRACIÓN" not in publico


def prueba_insertar_marcas_exige_la_marca():
    with pytest.raises(SystemExit):
        demo.insertar_marcas("<nav></nav>", demo.NAV_DEMO)


def prueba_tipo_de_caso():
    assert demo._tipo(["La propia fuente trae dos ubicaciones: …"]) == "dos_ubicaciones"
    assert demo._tipo(["La fecha 24-01-2013 no coincide con AÑO = 2021"]) == "fecha"
    assert demo._tipo(["Sin ubicación automática (difuso)"]) == "sin_ubicacion"
    assert demo._tipo(["La fuente no indica parroquia"]) == "otro"


def prueba_la_grabacion_de_qwen_es_coherente():
    g = demo.leer_grabacion()
    if g is None:
        pytest.skip("Sin grabación de Qwen")
    assert g["contexto"]["fecha"] == demo.FECHA_DEMO.isoformat()
    for clave in ("contenido", "instruccion_usuario", "modelo_descripcion", "fecha_grabacion"):
        assert g[clave]
    assert "EJEMPLO APROBADO" not in g["instruccion_usuario"]  # sin texto libre de personas
