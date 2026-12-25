"""Contraste con los mapas oficiales de vulnerabilidad, con geometrías ficticias (sin red)."""

from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd
import pytest
from shapely.geometry import LineString, Point

from guayaquil_resiliente.analisis import contraste_mapas as cm
from guayaquil_resiliente.analisis import pronostico as pr
from guayaquil_resiliente.configuracion import ZONA_HORARIA


def prueba_anio_de_marca():
    assert cm.anio_de_marca("vias_inundables", {"anio": "2024"}) == 2024
    assert cm.anio_de_marca("vias_inundables", {"anio": "2021-2023-2024-2025"}) == 2021
    assert cm.anio_de_marca("vias_inundables", {"anio": None}) is None
    assert cm.anio_de_marca("puntos_vulnerables_basura_2025", {}) == 2025
    assert cm.anio_de_marca("senaletica_amenaza_inundacion", {"FID": 1}) is None


@pytest.fixture
def marcas():
    # Dos tramos de 2021 que delimitan la cobertura (x de 615 a 630 km), un punto añadido en
    # 2025 y un punto sin fecha.
    return cm.MarcasOficiales(
        geometrias=[
            LineString([(615000, 9755000), (615000, 9765000)]),
            LineString([(630000, 9755000), (630000, 9765000)]),
            Point(625000, 9760000),
            Point(618000, 9760000),
        ],
        por_capa={"vias_inundables": 3, "senaletica_amenaza_inundacion": 1},
        faltantes=[],
        anios=[2021, 2021, 2025, None],
    )


def prueba_mapa_a_una_fecha_conserva_marcas_sin_fecha(marcas):
    m = marcas.hasta(2023)
    assert len(m.geometrias) == 3  # se quita solo la de 2025
    assert None in m.anios
    assert m.distancia(Point(625000, 9760000)) > 3000
    assert marcas.distancia(Point(625000, 9760000)) == 0


def _evento(crear_evento, x, y, dia=date(2024, 2, 1), **cambios):
    return crear_evento(
        geometria=Point(x, y),
        precision_m=200,
        fecha_hora_corte=datetime(dia.year, dia.month, dia.day, 18, tzinfo=ZONA_HORARIA),
        **cambios,
    )


def prueba_zonas_frente_al_mapa(marcas, crear_evento):
    registros = [
        _evento(crear_evento, 615300, 9760500),  # A: a 300 m de un tramo de 2021
        _evento(crear_evento, 625100, 9760100),  # B: cerca solo de la marca de 2025
        _evento(crear_evento, 625150, 9760150, date(2024, 3, 1)),  # B, otro día
        _evento(crear_evento, 621500, 9762500),  # C: lejos de todo, dentro de la cobertura
        _evento(crear_evento, 640000, 9760000),  # D: fuera de la cobertura del mapa
        _evento(crear_evento, 618100, 9760100),  # E: junto a la marca sin fecha
        _evento(crear_evento, 621600, 9762600, descartado=True, motivo_descarte="prueba"),
        _evento(crear_evento, 621700, 9762700, fecha_incierta=True),
    ]
    z = cm.zonas_frente_al_mapa(registros, marcas, anio_mapa=2023).set_index("zona")
    a, b, c, d, e = (z.loc[k] for k in ["615_9760", "625_9760", "621_9762", "640_9760", "618_9760"])
    assert not a.fuera_de_mapa and a.en_cobertura
    assert b.fuera_de_mapa and not b.fuera_mapa_vigente and b.anio_incorporacion == 2025
    assert b.n_dias == 2 and b.primer_reporte == "2024-02-01"
    assert c.fuera_de_mapa and c.fuera_mapa_vigente and pd.isna(c.anio_incorporacion)
    assert c.n_dias == 1  # el descartado y el de fecha incierta no cuentan
    assert not d.en_cobertura and not d.fuera_de_mapa  # fuera de la cobertura no se juzga
    assert not e.fuera_de_mapa  # una marca sin fecha se supone ya existente (prudente)
    r = cm.resumen_mapa(z.reset_index())
    assert r == {
        "zonas_en_cobertura": 4,
        "zonas_fuera_de_mapa": 2,
        "zonas_fuera_con_3_o_mas_dias": 0,
        "zonas_fuera_mapa_vigente": 1,
        "zonas_incorporadas_despues": 1,
    }


def prueba_precision_amplia_el_margen(marcas, crear_evento):
    # A 1 000 m del tramo: fuera con precisión 200 m (umbral 700), dentro con 800 m (umbral 1 300).
    fino = _evento(crear_evento, 616000, 9758000)
    grueso = crear_evento(
        geometria=Point(616000, 9758000), precision_m=800,
        fecha_hora_corte=fino.fecha_hora_corte,
    )  # fmt: skip
    assert cm.zonas_frente_al_mapa([fino], marcas).fuera_de_mapa.item()
    assert not cm.zonas_frente_al_mapa([grueso], marcas).fuera_de_mapa.item()


def prueba_sin_marcas_nada_queda_fuera(crear_evento):
    vacias = cm.MarcasOficiales([], {}, list(cm.CAPAS_MARCAS))
    z = cm.zonas_frente_al_mapa([_evento(crear_evento, 620000, 9760000)], vacias)
    assert not z.fuera_de_mapa.any()  # sin mapa no se afirma que algo «falta» en el mapa


# ------------------------------------------------------------------ validación fuera de muestra
INICIO = date(2015, 1, 1)
ZONAS = [f"{620 + i % 6}_{9757 + i // 6}" for i in range(24)]


@pytest.fixture(scope="module")
def tabla():
    rng = np.random.default_rng(1)
    n = 2000
    dias = [INICIO + timedelta(days=k) for k in range(n)]
    lluvia = pd.Series(rng.gamma(0.4, 12, n), index=dias)
    marea = pd.Series(3.6 + 0.6 * np.sin(np.arange(n) * 2 * np.pi / 14.77), index=dias)
    propension = np.linspace(-2, 2, len(ZONAS))
    eventos = [
        {"zona": z, "dia": d}
        for k, d in enumerate(dias)
        for z in np.array(ZONAS)[
            rng.random(len(ZONAS))
            < 1 / (1 + np.exp(-(-9 + 1.6 * np.log1p(lluvia.iloc[k]) + propension)))
        ]
    ]
    zonas = pd.DataFrame({"zona": ZONAS, "nombre": ZONAS, "lon": -79.9, "lat": -2.2})
    return pr.construir_tabla(zonas, pd.DataFrame(eventos), lluvia, marea)


def _zonas_mapa(fuera: set[str]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "zona": ZONAS,
            "nombre": ZONAS,
            "lon": -79.9,
            "lat": -2.2,
            "dist_min_m": [1500.0 if z in fuera else 50.0 for z in ZONAS],
            "fuera_de_mapa": [z in fuera for z in ZONAS],
            "anio_incorporacion": None,
            "primer_reporte": "2015-02-01",
        }
    )


def prueba_casos_fuera_de_muestra_cuentas_coherentes(tabla):
    fuera = set(ZONAS[-4:])  # las zonas con más propensión quedan «fuera del mapa»
    corte = INICIO + timedelta(days=1300)
    r = cm.casos_fuera_de_muestra(tabla, _zonas_mapa(fuera), corte, k=5)
    assert r["suficiente"]
    pos = tabla[(tabla.dia > np.datetime64(corte, "D")) & (tabla.y == 1)]
    assert r["reportes_evaluacion"] == len(pos)
    assert r["reportes_fuera_de_mapa"] == int(pos.zona.isin(fuera).sum())
    assert r["exhaustividad_fuera"]["a"] + r["exhaustividad_dentro"]["a"] == r["en_top_k"]
    assert r["exhaustividad_fuera"]["a"] == r["en_top_k_fuera_de_mapa"]
    assert r["zonas_por_dia"] == len(ZONAS)
    assert r["casos"] and {c["zona"] for c in r["casos"]} <= fuera
    for c in r["casos"]:
        assert all(f["dia"] > corte.isoformat() for f in c["detalle"])  # solo tras el corte
        assert c["mejor_puesto"] <= 5 and c["dias_en_top_k"] >= 1


def prueba_casos_fuera_de_muestra_sin_datos_suficientes(tabla):
    r = cm.casos_fuera_de_muestra(tabla, _zonas_mapa(set()), INICIO + timedelta(days=5))
    assert r["suficiente"] is False


# ------------------------------------------------------------------ página de la herramienta
def prueba_capas_del_mapa_separa_por_anio():
    from guayaquil_resiliente.aplicacion import pagina_contraste as pc

    r = {
        "anio_mapa": 2023,
        "marcas": [
            {"lon": -79.9, "lat": -2.1, "anio": 2021},
            {"lon": -79.9, "lat": -2.1, "anio": None},  # sin fecha: cuenta como mapa al corte
            {"lon": -79.9, "lat": -2.1, "anio": 2024},
        ],
        "zonas": [
            {
                "zona": "a",
                "nombre": "A",
                "lon": -79.9,
                "lat": -2.1,
                "n_dias": 3,
                "fuera_de_mapa": True,
            },
            {
                "zona": "b",
                "nombre": "B",
                "lon": -79.9,
                "lat": -2.1,
                "n_dias": 1,
                "fuera_de_mapa": False,
            },
        ],  # fmt: skip
        "fuera_de_muestra": {"casos": []},
    }
    capas = pc.capas_del_mapa(r)
    assert len(capas["mapa_al_corte"]) == 2 and len(capas["mapa_posterior"]) == 1
    assert list(capas["fuera"].zona) == ["a"]
    assert capas["casos"].empty


def prueba_tabla_caso_en_espanol():
    from guayaquil_resiliente.aplicacion import pagina_contraste as pc

    t = pc.tabla_caso(
        {
            "detalle": [
                {"dia": "2025-02-20", "lluvia_imerg_mm": 11.2, "pleamar_m": 3.54, "puesto": 1}
            ]
        }  # fmt: skip
    )
    assert list(t.columns) == [
        "Día con reporte",
        "Lluvia IMERG del día (mm, ≈10 km)",
        "Pleamar máxima INOCAR (m)",
        "Puesto en la lista del modelo",
    ]
