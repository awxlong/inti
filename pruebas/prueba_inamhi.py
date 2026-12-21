import pandas as pd
import pytest

from guayaquil_resiliente.ingesta.inamhi import (
    ErrorBoletin,
    analizar_boletin_diario,
    analizar_boletin_mensual,
    estaciones_guayaquil,
    leer_csv_mensual,
    normalizar_texto_pdf,
)

DIARIO = """BOLETÍN Nro 7 - 2027
Desde las 07h00 del 01-02-2027 hasta las 07h00 del 02-02-2027, se registraron lluvias.
El mayor acumulado se registró en la estación PVA Ficticia Norte, con 50,0 mm.
1. PVA Ficticia Norte                 50.0                  10. EMA Ficticia Sur          12,5
2. PVA Ficticia Este                   T                    EMA Ficticia Rural            0.0
 Tabla 1. Precipitación acumulada
3. PVA Fuera De Tabla                 99.9
"""

MENSUAL = """BOLETÍN Nro 2 - 2027
BOLETÍN CLIM ÁTICO GUAYAQUIL
Febrero 2027
el mayor acumulado se registró en la estación PVA Ficticia Norte, con un total de  900,0 mm.
1. PVA Ficticia Norte                900.0                  2. EMA Ficticia Sur         450,5
 Tabla 1: Precipitación acumulada
"""


def prueba_tildes_de_latex():
    assert normalizar_texto_pdf("Estaci´on Para´ıso Dur´an") == "Estación Paraíso Durán"
    assert normalizar_texto_pdf("CLIM ´ATICO") == "CLIMÁTICO"


def prueba_boletin_diario():
    b = analizar_boletin_diario(DIARIO)
    assert b["numero"] == "7-2027"
    assert b["inicio"].hour == 7 and b["fin"].day == 2
    por = {r["estacion"]: r for r in b["registros"]}
    assert set(por) == {
        "PVA Ficticia Norte",
        "EMA Ficticia Sur",
        "PVA Ficticia Este",
        "EMA Ficticia Rural",
    }
    assert por["EMA Ficticia Sur"]["precipitacion_mm"] == 12.5
    assert por["EMA Ficticia Rural"]["precipitacion_mm"] == 0.0  # cero medido, no faltante


def prueba_traza_no_es_cero_ni_faltante():
    r = {x["estacion"]: x for x in analizar_boletin_diario(DIARIO)["registros"]}
    assert r["PVA Ficticia Este"]["precipitacion_mm"] is None
    assert r["PVA Ficticia Este"]["traza"] is True


def prueba_boletin_mensual_ignora_prosa():
    b = analizar_boletin_mensual(MENSUAL)
    assert (b["anio"], b["mes"]) == (2027, 2)
    assert [r["estacion"] for r in b["registros"]] == ["PVA Ficticia Norte", "EMA Ficticia Sur"]


def prueba_boletin_sin_formato_falla():
    with pytest.raises(ErrorBoletin):
        analizar_boletin_diario("texto cualquiera")


def prueba_csv_mensual_vacios_son_nan(tmp_path):
    ruta = tmp_path / "p.csv"
    ruta.write_bytes(
        "Estacion;NombreEstacion;longitud2;latitud2;altitud;anio;ene;feb;mar;abr;may;jun;jul;"
        "ago;sep;oct;nov;dic\r\n"
        "M9999;ESTACIÓN FICTICIA;-79,9;-2,1;5;1997;10,5;;0;;;;;;;;;818,6\r\n".encode("iso-8859-1")
    )
    df = leer_csv_mensual(ruta)
    assert len(df) == 12
    assert df.loc[df.mes == 1, "precipitacion_mm"].item() == 10.5
    assert pd.isna(df.loc[df.mes == 2, "precipitacion_mm"].item())
    assert df.loc[df.mes == 3, "precipitacion_mm"].item() == 0.0
    assert df.nombre.iloc[0] == "ESTACIÓN FICTICIA"


def prueba_estaciones_filtradas_por_caja():
    datos = [
        {
            "id_estacion": 1,
            "codigo": "M1",
            "latitud": "-2.15",
            "longitud": "-79.90",
            "punto_obs": "FICTICIA GYE",
            "altitud": "5",
        },
        {
            "id_estacion": 2,
            "codigo": "M2",
            "latitud": "-0.2",
            "longitud": "-78.5",
            "punto_obs": "FICTICIA QUITO",
            "altitud": "2800",
        },
        {"id_estacion": 3, "codigo": "M3", "latitud": "", "longitud": "-79.9"},
    ]
    df = estaciones_guayaquil(datos)
    assert list(df.codigo) == ["M1"]
