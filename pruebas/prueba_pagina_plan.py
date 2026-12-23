from datetime import date

import pandas as pd

from guayaquil_resiliente.aplicacion import pagina_plan as pp


def prueba_pleamar_del_dia(tmp_path):
    ruta = tmp_path / "mareas.parquet"
    pd.DataFrame(
        {
            "fecha_hora": pd.to_datetime(
                ["2027-02-10 03:10", "2027-02-10 09:20", "2027-02-10 15:40", "2027-02-10 21:55"]
            ).tz_localize("America/Guayaquil"),
            "altura_m": [4.1, 0.6, 4.4, 0.7],
            "tipo": ["pleamar", "bajamar", "pleamar", "bajamar"],
            "fase_lunar": [None] * 4,
        }
    ).to_parquet(ruta)
    assert pp.pleamar_del_dia(date(2027, 2, 10), ruta) == (4.4, "15:40")
    assert pp.pleamar_del_dia(date(2027, 2, 11), ruta) == (None, None)  # sin dato: no se inventa
    assert pp.pleamar_del_dia(date(2027, 2, 10), tmp_path / "no.parquet") == (None, None)


def prueba_lluvia_previa_incompleta_es_none(tmp_path):
    ruta = tmp_path / "imerg.parquet"
    filas = [
        {
            "inicio": pd.Timestamp(f"2027-02-0{d}", tz="UTC"),
            "latitud": la,
            "longitud": lo,
            "precipitacion_mm": 2.0,
            "producto": "tardia",
        }
        for d in (7, 8)
        for la in range(5)
        for lo in range(3)
    ]  # falta el día 9
    pd.DataFrame(filas).to_parquet(ruta)
    assert pp.lluvia_previa_imerg(date(2027, 2, 10), ruta) is None
    assert pp.lluvia_previa_imerg(date(2027, 2, 9), ruta) is None  # falta el 6
    filas += [dict(f, inicio=pd.Timestamp("2027-02-09", tz="UTC")) for f in filas[:15]]
    pd.DataFrame(filas).to_parquet(ruta)
    assert pp.lluvia_previa_imerg(date(2027, 2, 10), ruta) == 6.0


def prueba_contexto_desde_pronostico():
    lista = pd.DataFrame(
        {
            "zona": ["z1", "z2"],
            "nombre": ["Uno", "Dos"],
            "orden": [1, 2],
            "n_dias": [4, 1],
            "a": [3, None],
            "b": [9, None],
        }
    )
    res = {
        "fecha": "2027-02-10",
        "lista": lista,
        "condiciones": {"lluvia_mm": 30, "pleamar_m": 4.2},
    }
    ctx = pp.contexto_desde_pronostico(res, "https://ejemplo.invalid/inamhi", "15:40")
    assert ctx["zonas"][0] == {
        "zona": "z1",
        "nombre": "Uno",
        "orden": 1,
        "n_dias": 4,
        "a": 3,
        "b": 9,
    }
    assert ctx["zonas"][1]["a"] is None and ctx["hora_pleamar"] == "15:40"
