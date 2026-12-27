import json

from guayaquil_resiliente.analisis import plan_vigilancia as pv
from guayaquil_resiliente.aplicacion.exportar_plan import (
    MINIMO_ZONAS_PUBLICAS,
    construir_datos_plan,
    zonas_ficticias,
)
from guayaquil_resiliente.aplicacion.importar_evaluaciones import FORMATO, importar


def prueba_sin_modelo_usa_datos_ficticios(crear_evento):
    from datetime import date

    d = construir_datos_plan([crear_evento()], borrador=True, hoy=date(2027, 1, 10))
    assert d["modo"] == "ficticio" and "modelo entrenado" in d["motivo_ficticio"]
    assert all(z["nombre"].startswith("Zona ficticia") for z in d["zonas"])
    assert d["ejemplos"] == [] and "RECOMENDACIÓN EXPERIMENTAL" in d["aviso_recomendacion"]
    # El filtro del navegador usa el mismo patrón que la herramienta interna.
    assert d["terminos_prohibidos"] == pv.TERMINOS_PROHIBIDOS.pattern
    assert {a["id"] for a in d["catalogo"]["acciones"]} == set(pv.cargar_catalogo()[1])


def prueba_ficticias_son_deterministas():
    a, b = zonas_ficticias(), zonas_ficticias()
    assert a == b and len(a[0]) >= MINIMO_ZONAS_PUBLICAS


def _evaluacion(ident="e1", **cambios):
    ctx = {
        "fecha": "2027-02-10",
        "lluvia_mm": 45.0,
        "fuente_pronostico": "INAMHI (ficticio)",
        "pleamar_m": 4.3,
        "hora_pleamar": "15:20",
        "zonas": [{"zona": "z1", "nombre": "Zona Ficticia 1", "orden": 1, "n_dias": 5}],
    }
    e = {
        "id": ident,
        "creado": "2027-02-09T20:00:00+00:00",
        "contexto": ctx,
        "plan_a": {"origen": "reglas", "resumen": "r",
                   "acciones": [{"id_accion": "verificar_sumideros", "zonas": ["z1"]}]},
        "plan_b": {"origen": "modelo_local", "resumen": "m",
                   "acciones": [{"id_accion": "confirmar_camaras", "zonas": ["z1", "z9"]},
                                {"id_accion": "accion_inventada"}]},
        "preferido": "A",
        "calificaciones": {"util": 5},
        "edicion": None,
        "comentario": None,
        "resultado": {"acciones": {"verificar_sumideros": ["si", "si"]}, "zonas_anegadas": ["z1"]},
    }  # fmt: skip
    e.update(cambios)
    return e


def prueba_importar_evaluaciones_del_sitio(tmp_path):
    with pv.RegistroPlanes(tmp_path / "p.duckdb") as reg:
        c = importar([_evaluacion(), _evaluacion("e2", edicion="Hay que evacuar")], reg)
        assert c == {"importadas": 1, "repetidas": 0, "rechazadas": 1, "con_resultado": 1}
        assert importar([_evaluacion()], reg)["repetidas"] == 1  # idempotente
        [comp] = reg.comparaciones()
        # El plan B se revalida: sin zonas ni acciones fuera de la lista o del catálogo.
        assert comp["plan_b"]["acciones"] == [
            {"id_accion": "confirmar_camaras", "zonas": ["z1"], "justificacion": ""}
        ]
        assert (
            reg.pesos_acciones()["verificar_sumideros"]
            > 0.5
            > reg.pesos_acciones()["confirmar_camaras"]
        )


def prueba_formato_desconocido_se_rechaza(tmp_path):
    import pytest

    from guayaquil_resiliente.aplicacion.importar_evaluaciones import leer_exportacion

    ruta = tmp_path / "x.json"
    ruta.write_text(json.dumps({"formato": "otro"}))
    with pytest.raises(ValueError, match=FORMATO):
        leer_exportacion(ruta)
