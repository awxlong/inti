"""Pruebas del cliente ArcGIS REST con un servidor simulado (sin red)."""

import json

import pytest
import requests

from guayaquil_resiliente.ingesta.arcgis_rest import (
    ClienteArcGIS,
    ErrorArcGIS,
    esri_a_shapely,
    leer_original,
    verificar_archivo,
)

URL = "https://servidor.invalid/arcgis/rest/services/Prueba/MapServer"


def _cuadrado(x0, y0, lado=100):
    # Esri: anillo exterior en sentido horario
    return [[x0, y0], [x0, y0 + lado], [x0 + lado, y0 + lado], [x0 + lado, y0], [x0, y0]]


def _entidades(n):
    return [
        {
            "attributes": {
                "OBJECTID": i,
                "SECT_NOMEN": f"SECTOR FICTICIO {i}",
                "created_user": "usuario.municipal",
            },
            "geometry": {"rings": [_cuadrado(620000 + 200 * i, 9760000)]},
        }
        for i in range(1, n + 1)
    ]


class Respuesta:
    def __init__(self, datos, estado=200):
        self._datos, self.status_code = datos, estado

    def json(self):
        return self._datos


class SesionFicticia:
    """Simula el MapServer: metadatos, conteo y consulta paginada."""

    def __init__(self, metadatos, entidades, fallos=0, sr=32717):
        self.metadatos, self.entidades = metadatos, entidades
        self.fallos, self.sr = fallos, sr
        self.llamadas = []

    def get(self, url, params=None, timeout=None):
        self.llamadas.append((url, dict(params or {}), timeout))
        if self.fallos:
            self.fallos -= 1
            raise requests.ConnectionError("red caída (simulada)")
        if url.endswith("/query"):
            if params.get("returnCountOnly") == "true":
                return Respuesta({"count": len(self.entidades)})
            ini, n = int(params["resultOffset"]), int(params["resultRecordCount"])
            pagina = self.entidades[ini : ini + n]
            return Respuesta(
                {
                    "geometryType": "esriGeometryPolygon",
                    "spatialReference": {"wkid": self.sr, "latestWkid": self.sr},
                    "fields": self.metadatos["fields"],
                    "features": pagina,
                    "exceededTransferLimit": ini + n < len(self.entidades),
                }
            )
        if url.endswith("/99"):
            return Respuesta(self.metadatos)
        return Respuesta({"spatialReference": {"wkid": 32717}, "maxRecordCount": 1000})


@pytest.fixture(autouse=True)
def sin_esperas(monkeypatch):
    """Los reintentos no duermen durante las pruebas."""
    monkeypatch.setattr(ClienteArcGIS._pedir.retry, "sleep", lambda _s: None)


@pytest.fixture
def metadatos(datos_ficticios):
    return json.loads((datos_ficticios / "arcgis_capa_metadatos.json").read_text("utf-8"))


def prueba_paginacion_respeta_max_record_count(metadatos):
    sesion = SesionFicticia(metadatos, _entidades(5))
    cliente = ClienteArcGIS(URL, sesion=sesion)
    paginas = list(cliente.iterar_paginas(99))
    assert [len(p["features"]) for p in paginas] == [2, 2, 1]
    consultas = [p for u, p, _ in sesion.llamadas if u.endswith("/query")]
    assert [c["resultOffset"] for c in consultas] == [0, 2, 4]
    assert all(c["outSR"] == 32717 and c["f"] == "json" for c in consultas)
    assert all(t is not None for _, _, t in sesion.llamadas)  # siempre con tiempo de espera


def prueba_descarga_guarda_original_hash_y_procedencia(metadatos, tmp_path):
    cliente = ClienteArcGIS(URL, sesion=SesionFicticia(metadatos, _entidades(5)))
    r = cliente.descargar_capa(99, tmp_path)
    assert r.n_entidades == 5
    assert verificar_archivo(r.ruta_datos, r.ruta_procedencia)
    procedencia = json.loads(r.ruta_procedencia.read_text("utf-8"))
    assert procedencia["sha256"] == r.sha256
    assert "no redistribuir" in procedencia["licencia"]
    # un cambio en el original se detecta
    r.ruta_datos.write_text(r.ruta_datos.read_text("utf-8").replace("1", "2"), "utf-8")
    assert not verificar_archivo(r.ruta_datos, r.ruta_procedencia)


def prueba_leer_original_descarta_campos_personales(metadatos, tmp_path):
    cliente = ClienteArcGIS(URL, sesion=SesionFicticia(metadatos, _entidades(3)))
    r = cliente.descargar_capa(99, tmp_path)
    entidades = leer_original(r.ruta_datos)
    assert len(entidades) == 3
    assert all("created_user" not in e["atributos"] for e in entidades)
    assert entidades[0]["geometria"].area == pytest.approx(10_000)


def prueba_reintenta_errores_transitorios_limitadamente(metadatos):
    sesion = SesionFicticia(metadatos, _entidades(1), fallos=2)
    assert ClienteArcGIS(URL, sesion=sesion).contar(99) == 1
    sesion = SesionFicticia(metadatos, _entidades(1), fallos=10)
    with pytest.raises(ErrorArcGIS, match="Sin respuesta"):
        ClienteArcGIS(URL, sesion=sesion).contar(99)
    assert len(sesion.llamadas) == 3  # REINTENTOS_MAXIMOS


def prueba_error_arcgis_en_cuerpo_200_se_informa_en_espanol(metadatos):
    class SesionError(SesionFicticia):
        def get(self, url, params=None, timeout=None):
            return Respuesta({"error": {"code": 400, "message": "Invalid query"}})

    with pytest.raises(ErrorArcGIS, match="ArcGIS devolvió el error 400"):
        ClienteArcGIS(URL, sesion=SesionError(metadatos, [])).metadatos_capa(99)


def prueba_crs_inesperado_se_rechaza(metadatos):
    cliente = ClienteArcGIS(URL, sesion=SesionFicticia(metadatos, _entidades(1), sr=4326))
    with pytest.raises(ErrorArcGIS, match="referencia espacial"):
        list(cliente.iterar_paginas(99))


def prueba_descarga_incompleta_no_se_guarda(metadatos, tmp_path):
    class SesionMentirosa(SesionFicticia):
        def get(self, url, params=None, timeout=None):
            if params and params.get("returnCountOnly") == "true":
                return Respuesta({"count": 10})
            return super().get(url, params, timeout)

    cliente = ClienteArcGIS(URL, sesion=SesionMentirosa(metadatos, _entidades(3)))
    with pytest.raises(ErrorArcGIS, match="incompleta"):
        cliente.descargar_capa(99, tmp_path)
    assert not list(tmp_path.iterdir())


def prueba_poligono_con_hueco_se_reconstruye():
    exterior = _cuadrado(620000, 9760000, 300)
    hueco = list(reversed(_cuadrado(620100, 9760100, 100)))  # antihorario = hueco
    poligono = esri_a_shapely({"rings": [exterior, hueco]})
    assert poligono.is_valid
    assert poligono.area == pytest.approx(300 * 300 - 100 * 100)


def prueba_geometria_nula_devuelve_none():
    assert esri_a_shapely(None) is None
    assert esri_a_shapely({"x": None, "y": None}) is None
