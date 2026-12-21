"""Prueba de humo de la interfaz Streamlit en modo demostración (sin navegador ni red)."""

from pathlib import Path

import pytest

from guayaquil_resiliente import configuracion

APP = Path(__file__).parents[1] / "src/guayaquil_resiliente/aplicacion/captura.py"


@pytest.fixture
def app(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setattr(configuracion, "RUTA_TOPONIMOS", tmp_path / "no_existe.yaml")
    monkeypatch.setattr(configuracion, "PROCESADOS", tmp_path)
    monkeypatch.setattr(configuracion, "RUTA_INVENTARIO", tmp_path / "real.duckdb")
    return AppTest.from_file(str(APP), default_timeout=30)


def prueba_modo_demo_marcado_y_flujo_completo(app, tmp_path):
    app.run()
    assert not app.exception
    assert any("DEMOSTRACIÓN CON DATOS FICTICIOS" in e.value for e in app.error)
    assert any("911" in w.value for w in app.warning)

    app.text_input[0].input("https://ejemplo.invalid/boletin/1")  # URL
    app.text_area[0].input("Sector Ficticio Alfa\nLugar Inexistente")
    app.button[0].click().run()
    assert not app.exception
    assert len(app.expander) == 2

    for casilla in app.checkbox:
        if casilla.label == "Revisé esta ubicación":
            casilla.check()
    app.run()
    next(b for b in app.button if b.label == "Guardar en el inventario").click().run()
    assert not app.exception
    assert any("Guardados 2 registros" in s.value for s in app.success)

    from guayaquil_resiliente.inventario.almacenamiento import Almacen

    assert not (tmp_path / "real.duckdb").exists()  # la demo nunca toca la base real
    with Almacen(tmp_path / "inventario_demo.duckdb") as a:
        registros = a.leer()
    assert sorted(r.publicable for r in registros) == [False, True]
