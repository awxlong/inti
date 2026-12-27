from datetime import datetime, timedelta

from guayaquil_resiliente import configuracion
from guayaquil_resiliente.aplicacion import actualizacion
from guayaquil_resiliente.aplicacion.actualizacion import Paso, texto_notificacion


def prueba_frecuencias_y_fallos_aislados(tmp_path, monkeypatch):
    monkeypatch.setattr(configuracion, "PROCESADOS", tmp_path)
    monkeypatch.setattr(configuracion, "RUTA_INVENTARIO", tmp_path / "no_existe.duckdb")
    monkeypatch.setattr(actualizacion, "RAIZ", tmp_path)
    pasos = [
        Paso("a", ["a.py"], 4, ""),
        Paso("b", ["b.py"], 4, ""),
        Paso("c", ["c.py"], 4, "", codigos_omitido=(2,)),
    ]
    codigos = {"a": 0, "b": 1, "c": 2}
    llamados = []

    def ejecutor(paso, registro):
        llamados.append(paso.nombre)
        return codigos[paso.nombre], f"salida de {paso.nombre}"

    ahora = datetime(2027, 1, 10, 9, 30, tzinfo=configuracion.ZONA_HORARIA)
    r = actualizacion.actualizar(pasos, ejecutor, ahora=ahora)
    assert llamados == ["a", "b", "c"]  # un fallo no detiene a los demás
    ok = {p["nombre"]: (p["ok"], p["omitido"]) for p in r["pasos"]}
    assert ok == {"a": (True, False), "b": (False, False), "c": (True, True)}
    assert "fallaron: b" in texto_notificacion(r)

    llamados.clear()
    actualizacion.actualizar(pasos, ejecutor, ahora=ahora + timedelta(hours=1))
    assert llamados == ["b", "c"]  # «a» tuvo éxito hace 1 h y le toca cada 4 h
    llamados.clear()
    actualizacion.actualizar(pasos, ejecutor, ahora=ahora + timedelta(hours=5))
    assert llamados == ["a", "b", "c"]
    assert (tmp_path / "estado_actualizacion.json").exists()


def prueba_texto_notificacion():
    assert texto_notificacion({"pendientes": {}, "pasos": []}) is None
    t = texto_notificacion({"pendientes": {"casos": 3, "bloque": 0, "lluvia": 1}, "pasos": []})
    assert t == "3 casos para decidir; 1 datos de lluvia por revisar"


def prueba_no_repite_el_mismo_aviso():
    p = {"casos": 3, "bloque": 0, "lluvia": 0}
    assert texto_notificacion({"pendientes": p, "pendientes_previos": p, "pasos": []}) is None
    fallo = [{"nombre": "inamhi", "ok": False}]
    assert "inamhi" in texto_notificacion(
        {"pendientes": p, "pendientes_previos": p, "pasos": fallo}
    )


def prueba_programador_windows_y_cron():
    import importlib.util

    from guayaquil_resiliente.configuracion import RAIZ

    spec = importlib.util.spec_from_file_location(
        "programar", RAIZ / "scripts" / "programar_actualizacion.py"
    )
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    c = m.comando_windows(r"C:\Users\x\.local\bin\uv.exe")
    assert c[:2] == ["schtasks", "/Create"] and c[c.index("/ST") + 1] == "09:30"
    assert c[c.index("/RI") + 1] == "300"  # cada 5 h → 09:30, 14:30, 19:30
    assert "actualizar_todo.py" in c[c.index("/TR") + 1]
    assert m.linea_cron("/usr/bin/uv").startswith("30 9,14,19 * * *")


def prueba_aviso_de_planes_sin_resultado():
    t = texto_notificacion({"pendientes": {"planes": 2}, "pasos": []})
    assert t == "2 planes de vigilancia esperan su resultado"


def prueba_ciclo_semanal_en_pasos():
    from guayaquil_resiliente.aplicacion.actualizacion import pasos_por_defecto

    paso = next(p for p in pasos_por_defecto() if p.nombre == "plan_semanal")
    assert paso.cada_horas == 24 * 7 and paso.argumentos == ["scripts/ciclo_semanal_plan.py"]
