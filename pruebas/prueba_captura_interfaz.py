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
    app.sidebar.radio[0].set_value("Capturar boletín").run()
    assert not app.exception

    app.text_input[0].input("https://ejemplo.invalid/boletin/1")  # URL
    lugares = next(t for t in app.text_area if t.label.startswith("2. Lugares"))
    lugares.input("Sector Ficticio Alfa\nLugar Inexistente")
    next(b for b in app.button if b.label == "Geocodificar lugares").click().run()
    assert not app.exception
    assert len([e for e in app.expander if not e.label.startswith("Opcional")]) == 2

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


def prueba_revision_en_bloque_y_uno_a_uno(app, tmp_path, crear_evento):
    """Flujo de la persona revisora: aprobar el bloque verificado y decidir un caso dudoso."""
    from guayaquil_resiliente.inventario.almacenamiento import Almacen
    from guayaquil_resiliente.inventario.revision import Evaluacion

    bueno1, bueno2 = (
        crear_evento(revisado_por_persona=False),
        crear_evento(revisado_por_persona=False, toponimo_original="Sector Ficticio Beta"),
    )
    dudoso = crear_evento(
        revisado_por_persona=False,
        toponimo_original="Lugar Dudoso",
        geometria=None,
        tipo_ubicacion=None,
        precision_m=None,
        metodo_geocodificacion=None,
    )
    malo = crear_evento(revisado_por_persona=False, toponimo_original="Lugar Para Descartar")
    duda = Evaluacion(dudoso.id_registro)
    duda.fallo("Sin ubicación automática.")
    duda.alternativas.append(
        {
            "etiqueta": "Candidato",
            "x": 620100.0,
            "y": 9760100.0,
            "precision_m": 300,
            "tipo_ubicacion": "sector",
            "metodo": "prueba",
        }
    )
    duda2 = Evaluacion(malo.id_registro)
    duda2.fallo("Fecha contradictoria.")
    with Almacen(tmp_path / "inventario_demo.duckdb") as a:
        a.guardar([bueno1, bueno2, dudoso, malo])
        a.guardar_evaluaciones(
            [Evaluacion(bueno1.id_registro), Evaluacion(bueno2.id_registro), duda, duda2]
        )

    app.run()
    assert not app.exception
    boton = next(b for b in app.button if b.label.startswith("✅ Aprobar 2"))
    assert boton.disabled  # hay que confirmar antes
    next(c for c in app.checkbox if c.label.startswith("Revisé el mapa")).check().run()
    next(b for b in app.button if b.label.startswith("✅ Aprobar 2")).click().run()
    assert not app.exception

    # Caso dudoso: elegir la alternativa A y aprobar.
    radio = next(r for r in app.radio if r.label.startswith("¿Qué ubicación"))
    radio.set_value(next(o for o in radio.options if o.startswith("A:"))).run()
    next(b for b in app.button if b.label == "✅ Aprobar").click().run()
    assert not app.exception
    # Siguiente caso: descartar.
    next(b for b in app.button if b.label == "🗑️ Descartar").click().run()
    assert not app.exception

    with Almacen(tmp_path / "inventario_demo.duckdb") as a:
        r = {x.toponimo_original: x for x in a.leer()}
    assert r["Sector Ficticio Alfa"].metodo_revision == "lote_tras_verificacion_automatica"
    assert r["Lugar Dudoso"].revisado_por_persona and r["Lugar Dudoso"].precision_m == 300
    assert r["Lugar Dudoso"].metodo_revision == "individual"
    assert r["Lugar Para Descartar"].descartado and not r["Lugar Para Descartar"].publicable


def prueba_ruta_visible_no_muestra_usuario(tmp_path):
    from guayaquil_resiliente.aplicacion.captura import ruta_visible
    from guayaquil_resiliente.configuracion import RAIZ

    assert ruta_visible(RAIZ / "datos" / "procesados" / "x.duckdb") == "datos/procesados/x.duckdb"
    assert ruta_visible(tmp_path / "y.duckdb") == "y.duckdb"
