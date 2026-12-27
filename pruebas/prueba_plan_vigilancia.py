import json
from datetime import date, datetime, timedelta

import pytest

from guayaquil_resiliente import llm_local
from guayaquil_resiliente.analisis import plan_vigilancia as pv


@pytest.fixture
def catalogo():
    return pv.cargar_catalogo()[1]


@pytest.fixture
def ctx():
    zonas = [
        {"zona": f"z{i}", "nombre": f"Zona Ficticia {i}", "orden": i, "a": 3, "b": 9, "n_dias": 5}
        for i in range(1, 7)
    ]
    return {
        "fecha": "2027-02-10",
        "lluvia_mm": 45.0,
        "fuente_pronostico": "INAMHI (ficticio)",
        "pleamar_m": 4.3,
        "hora_pleamar": "15:20",
        "zonas": zonas,
    }


def prueba_catalogo_respeta_limites(catalogo):
    for a in catalogo.values():
        assert not pv.TERMINOS_PROHIBIDOS.search(a.texto), a.id


def prueba_reglas_usan_condiciones(ctx, catalogo):
    plan = pv.plan_por_reglas(ctx, catalogo)
    ids = [a["id_accion"] for a in plan.acciones]
    assert {"verificar_sumideros", "inspeccion_en_pleamar", "consultar_equipos_bombeo"} <= set(ids)
    seco = pv.plan_por_reglas(dict(ctx, lluvia_mm=0, pleamar_m=3.0), catalogo)
    assert {a["id_accion"] for a in seco.acciones} == {
        "difundir_solo_oficial",
        "registrar_resultado",
    }
    assert "3 de 9 días" in plan.acciones[0]["justificacion"]
    assert "5 días con reportes desde 2011" in plan.acciones[0]["justificacion"]


def prueba_filtro_quita_inventos_y_terminos_prohibidos(ctx, catalogo):
    datos = {
        "resumen": "Evacuar a los vecinos de la zona 1",
        "acciones": [
            {"id_accion": "verificar_sumideros", "zonas": ["z1", "z99"], "justificacion": "ok"},
            {"id_accion": "cerrar_calles", "zonas": ["z1"]},
            {
                "id_accion": "inspeccion_en_pleamar",
                "zonas": ["z2"],
                "justificacion": "Hay 80 % de probabilidad de que se inundará",
            },
        ],
    }
    plan = pv.validar_plan(datos, ctx, catalogo, "modelo_local")
    assert plan.resumen == ""
    assert [a["id_accion"] for a in plan.acciones] == [
        "verificar_sumideros",
        "inspeccion_en_pleamar",
    ]
    assert plan.acciones[0]["zonas"] == ["z1"]
    assert plan.acciones[1]["justificacion"] == ""
    assert len(plan.rechazos) == 4  # resumen, zona inventada, acción inventada, justificación


def _servidor(monkeypatch, contenido):
    import io

    class R(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def abrir(peticion, timeout):
        cuerpo = {"choices": [{"message": {"content": contenido}}]}
        return R(json.dumps(cuerpo).encode())

    monkeypatch.setattr(llm_local.urllib.request, "urlopen", abrir)


def prueba_par_a_ciegas_con_modelo(monkeypatch, ctx, catalogo):
    _servidor(
        monkeypatch,
        json.dumps(
            {
                "resumen": "Borrador del modelo.",
                "acciones": [
                    {
                        "id_accion": "revisar_canales",
                        "zonas": ["z3"],
                        "justificacion": "3 de 9 días",
                    }
                ],
            }
        ),
    )
    a, b, nota = pv.generar_par(ctx, catalogo, semilla=1)
    assert nota is None and {a.origen, b.origen} == {"reglas", "modelo_local"}


def prueba_sin_modelo_queda_solo_reglas(monkeypatch, ctx, catalogo):
    def falla(*a, **k):
        raise ConnectionRefusedError

    monkeypatch.setattr(llm_local.urllib.request, "urlopen", falla)
    a, b, nota = pv.generar_par(ctx, catalogo)
    assert a.origen == "reglas" and b is None and "no disponible" in nota


def prueba_llm_remoto_rechazado(monkeypatch):
    monkeypatch.setenv("GR_LLM_URL", "https://api.ejemplo.invalid/v1")
    with pytest.raises(ValueError, match="local"):
        llm_local.chat_json("s", "u")


def prueba_aprendizaje_y_exportacion(tmp_path, ctx, catalogo):
    ctx = dict(ctx, lluvia_mm=15.0)  # con 15 mm las reglas no proponen «confirmar_camaras»
    reglas = pv.plan_por_reglas(ctx, catalogo)
    otro = pv.Plan(
        "modelo_local",
        [{"id_accion": "confirmar_camaras", "zonas": ["z1"], "justificacion": ""}],
        "Otro",
    )
    with pv.RegistroPlanes(tmp_path / "p.duckdb") as reg:
        with pytest.raises(ValueError, match="no permitidos"):
            reg.guardar_comparacion(
                ctx, reglas, otro, "A", {"util": 5}, "v", edicion="Recomendar evacuar"
            )
        ident = reg.guardar_comparacion(
            ctx,
            reglas,
            otro,
            "A",
            {"util": 5, "claro": 4},
            "v",
            edicion="Versión corregida: verificar sumideros.",
        )
        pesos = reg.pesos_acciones()
        assert pesos["verificar_sumideros"] > 0.5 > pesos["confirmar_camaras"]
        assert reg.ejemplos(ctx, catalogo) == ["Versión corregida: verificar sumideros."]
        assert [c["id"] for c in reg.pendientes_de_resultado(date(2027, 2, 11))] == [ident]
        assert reg.pendientes_de_resultado(date(2027, 2, 9)) == []  # aún no ocurre
        reg.guardar_resultado(ident, {"verificar_sumideros": ("si", "no")}, ["z1"])
        assert reg.pesos_acciones()["verificar_sumideros"] < pesos["verificar_sumideros"]
        assert reg.pendientes_de_resultado(date(2027, 2, 11)) == []
        n = reg.exportar_preferencias(tmp_path / "pref.jsonl", catalogo)
    fila = json.loads((tmp_path / "pref.jsonl").read_text("utf-8"))
    assert n == 1 and fila["chosen"].startswith("Versión corregida")
    assert "confirmar" in fila["rejected"].lower() or "cámaras" in fila["rejected"]


def prueba_al_modelo_solo_van_10_zonas(ctx, catalogo):
    """Error corregido: con 20 zonas la respuesta superaba el límite de tokens y se cortaba."""
    muchas = dict(
        ctx, zonas=[dict(ctx["zonas"][0], zona=f"z{i}", nombre=f"Zona {i}") for i in range(20)]
    )
    texto = pv.instruccion_usuario(muchas, catalogo, {}, [])
    assert '"z9"' in texto and '"z10"' not in texto


def prueba_resumen_semanal(tmp_path, ctx, catalogo):
    ctx = dict(ctx, lluvia_mm=15.0)  # con 15 mm las reglas no proponen «confirmar_camaras»
    reglas = pv.plan_por_reglas(ctx, catalogo)
    otro = pv.Plan(
        "modelo_local",
        [{"id_accion": "confirmar_camaras", "zonas": ["z1"], "justificacion": ""}],
        "Otro",
    )
    hoy = max(datetime.now(pv.ZONA_HORARIA).date(), date(2027, 2, 11))
    with pv.RegistroPlanes(tmp_path / "p.duckdb") as reg:
        vacio = reg.resumen_semanal(hoy)
        assert vacio["comparaciones_totales"] == 0 and vacio["planes_sin_resultado"] == 0
        reg.guardar_comparacion(ctx, reglas, otro, "A", {"util": 4}, "v")
        r = reg.resumen_semanal(hoy)
        despues = reg.resumen_semanal(hoy + timedelta(days=30))
    assert r["comparaciones_totales"] == 1 and r["pares_preferencia"] == 1
    assert r["planes_sin_resultado"] == 1  # el 2027-02-10 ya pasó y falta «qué sirvió»
    assert r["acciones_peor_valoradas"][0]["id_accion"] == "confirmar_camaras"
    assert r["acciones_mejor_valoradas"][0]["peso"] > 0.5
    # Pasada la semana, la comparación ya no cuenta como «de la semana».
    assert despues["comparaciones_semana"] == 0 and despues["comparaciones_totales"] == 1
