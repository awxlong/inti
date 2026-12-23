import io
from datetime import UTC, datetime, timedelta

import h5py
import numpy as np
import pandas as pd
import pytest

from guayaquil_resiliente.ingesta import nasa_imerg
from guayaquil_resiliente.ingesta.nasa_imerg import (
    LATITUDES,
    LONGITUDES,
    PRODUCTOS,
    ErrorIMERG,
    Granulo,
    acumulados,
    indice_latitud,
    indice_longitud,
    leer_subconjunto,
    restriccion_dap4,
)


def _nc4(valores, unidades="mm/hr", lat=LATITUDES, lon=LONGITUDES):
    b = io.BytesIO()
    with h5py.File(b, "w") as f:
        g = f.create_group("Grid")
        d = g.create_dataset("precipitation", data=np.array(valores, dtype="f4")[None, :, :])
        d.attrs["units"] = unidades
        d.attrs["_FillValue"] = np.float32(-9999.9)
        g.create_dataset("lat", data=np.array(lat))
        g.create_dataset("lon", data=np.array(lon))
    return b.getvalue()


def _granulo(paso="media_hora", horas=0.5):
    inicio = datetime(2027, 1, 10, 5, 0, tzinfo=UTC)
    return Granulo(
        "G1",
        inicio,
        inicio + timedelta(hours=horas) - timedelta(seconds=1),
        "https://opendap.earthdata.nasa.gov/x",
        PRODUCTOS[(paso, "tardia")],
    )


def prueba_indices_de_celdas():
    assert indice_longitud(-80.05) == 999 and indice_longitud(-79.85) == 1001
    assert indice_latitud(-2.35) == 876 and indice_latitud(-1.95) == 880
    assert restriccion_dap4("media_hora").startswith("/Grid/precipitation[0][999:1001][876:880]")


def prueba_diario_sin_grupo_grid():
    """Error corregido: al diario se le pedía /Grid/... y OPeNDAP respondía 400."""
    assert restriccion_dap4("dia").startswith("/precipitation[0][999:1001][876:880];/lat")
    assert "Grid" not in restriccion_dap4("dia")


def prueba_unidades_con_mayuscula():
    """Los archivos de media hora reales usan el atributo «Units», no «units»."""
    b = io.BytesIO()
    with h5py.File(b, "w") as f:
        g = f.create_group("Grid")
        d = g.create_dataset("precipitation", data=np.full((1, 3, 5), 2.0, dtype="f4"))
        d.attrs["Units"] = "mm/hr"
        g.create_dataset("lat", data=np.array(LATITUDES))
        g.create_dataset("lon", data=np.array(LONGITUDES))
    assert leer_subconjunto(b.getvalue(), _granulo())[0]["precipitacion_mm"] == 1.0


def prueba_media_hora_convierte_tasa_a_mm_y_respeta_faltantes():
    valores = np.full((3, 5), 4.0)
    valores[0, 0] = -9999.9
    filas = leer_subconjunto(_nc4(valores), _granulo())
    assert len(filas) == 15
    assert filas[0]["precipitacion_mm"] is None  # relleno: nunca 0
    assert filas[1]["precipitacion_mm"] == 2.0  # 4 mm/h durante media hora


def prueba_diario_en_mm():
    filas = leer_subconjunto(_nc4(np.full((3, 5), 12.5), "mm/day"), _granulo("dia", 24))
    assert {f["precipitacion_mm"] for f in filas} == {12.5}


def prueba_celdas_equivocadas_fallan():
    with pytest.raises(ErrorIMERG, match="no son las pedidas"):
        leer_subconjunto(_nc4(np.zeros((3, 5)), lat=[0, 1, 2, 3, 4]), _granulo())


def prueba_respuesta_no_hdf5_explica_credenciales():
    with pytest.raises(ErrorIMERG, match="GESDISC"):
        leer_subconjunto(b"<html>Login</html>", _granulo())


def prueba_acumulados_no_rellenan_huecos():
    inicio = pd.Timestamp("2027-01-10 00:00", tz="UTC")
    filas = []
    for k in range(48):
        for la in LATITUDES:
            filas.append(
                {
                    "inicio": inicio + pd.Timedelta(minutes=30 * k),
                    "latitud": la,
                    "precipitacion_mm": 1.0,
                }
            )
    serie = pd.DataFrame(filas)
    fin = (inicio + pd.Timedelta(hours=24)).tz_convert("America/Guayaquil")
    a = acumulados(serie, fin, horas=(1, 6, 24, 72))
    assert a[1] == 2.0 and a[6] == 12.0 and a[24] == 48.0
    assert a[72] is None  # faltan días: no se inventa


def prueba_leer_env(tmp_path, monkeypatch):
    monkeypatch.delenv("EARTHDATA_USUARIO", raising=False)
    env = tmp_path / ".env"
    env.write_text("EARTHDATA_USUARIO='ficticio'\nEARTHDATA_CONTRASENA=\n")
    assert nasa_imerg._leer_env("EARTHDATA_USUARIO", env) == "ficticio"
    assert nasa_imerg._leer_env("EARTHDATA_CONTRASENA", env) is None


def prueba_token_no_viaja_fuera_de_la_nasa():
    import requests

    s = nasa_imerg.SesionEarthdata()
    s._token = "t"
    previa = requests.Request("GET", "https://opendap.earthdata.nasa.gov/a").prepare()
    respuesta = requests.Response()
    respuesta.request = previa
    a_s3 = requests.Request(
        "GET", "https://bucket.s3.amazonaws.com/x", headers={"Authorization": "Bearer t"}
    ).prepare()
    s.rebuild_auth(a_s3, respuesta)
    assert "Authorization" not in a_s3.headers
    a_nasa = requests.Request(
        "GET", "https://data.gesdisc.earthdata.nasa.gov/x", headers={"Authorization": "Bearer t"}
    ).prepare()
    s.rebuild_auth(a_nasa, respuesta)
    assert a_nasa.headers["Authorization"] == "Bearer t"
