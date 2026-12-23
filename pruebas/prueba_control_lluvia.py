from datetime import date

import pandas as pd

from guayaquil_resiliente.analisis.control_lluvia import (
    aviso_desactualizado,
    clave,
    controlar_diarios,
    guardar_decision,
    leer_decisiones,
)


def _boletin(dia, valores):
    inicio = pd.Timestamp(f"{dia} 07:00", tz="America/Guayaquil")
    return [
        {
            "inicio": inicio,
            "fin": inicio + pd.Timedelta(days=1),
            "estacion": e,
            "precipitacion_mm": v,
            "traza": v is None,
            "archivo": "x.pdf",
        }
        for e, v in valores.items()
    ]


def _datos():
    filas = []
    for d in ("2027-01-01", "2027-01-02", "2027-01-03"):
        filas += _boletin(d, {"PVA Uno": 10.0, "PVA Dos": 0.0, "EMA Tres": None, "PVA Cuatro": 5.0})
    filas += _boletin(
        "2027-01-04", {"PVA Uno": 250.0, "PVA Nueva": 3.0, "PVA Dos": 0.0, "EMA Tres": 1.0}
    )
    filas += _boletin("2027-01-05", {"PVA Uno": 1.0})  # boletín incompleto
    return pd.DataFrame(filas)


def prueba_controles():
    df = controlar_diarios(_datos())
    estado = {(r.inicio.day, r.estacion): (r.estado, r.motivos) for r in df.itertuples()}
    assert estado[(1, "PVA Uno")][0] == "valido_automatico"
    assert estado[(1, "EMA Tres")][0] == "valido_automatico"  # traza no es un problema
    assert "excepcional" in estado[(4, "PVA Uno")][1]
    assert "no aparecía" in estado[(4, "PVA Nueva")][1]
    assert "quizá se leyó mal" in estado[(5, "PVA Uno")][1]
    assert estado[(4, "PVA Dos")][0] == "valido_automatico"


def prueba_decision_humana_prevalece(tmp_path):
    datos = _datos()
    fila = datos[(datos.estacion == "PVA Uno") & (datos.precipitacion_mm == 250.0)].iloc[0]
    ruta = tmp_path / "decisiones.json"
    guardar_decision(clave(fila), "aprobado", ruta=ruta)
    df = controlar_diarios(datos, leer_decisiones(ruta))
    assert df.loc[df.precipitacion_mm == 250.0, "estado"].item() == "aprobado"


def prueba_aviso_boletin_viejo():
    assert "no lo ha actualizado" in aviso_desactualizado(_datos(), hoy=date(2027, 2, 1))
    assert aviso_desactualizado(_datos(), hoy=date(2027, 1, 6)) is None
