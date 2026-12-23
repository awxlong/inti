import io
import json

import pytest

from guayaquil_resiliente.inventario import extraccion_llm
from guayaquil_resiliente.inventario.extraccion_llm import (
    extraer_lugares,
    separar_por_reglas,
    verificar,
)

TEXTO = (
    "Corte 07h00. Acumulación de agua en: Calle Ficticia y Av. Inventada; "
    "Cooperativa Ficticia 2, sector Norte. Personal de SEGURA EP trabaja en el sitio."
)


class _Respuesta(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _servidor_falso(monkeypatch, contenido):
    llamadas = []

    def abrir(peticion, timeout):
        llamadas.append(json.loads(peticion.data))
        cuerpo = {"choices": [{"message": {"content": contenido}}]}
        return _Respuesta(json.dumps(cuerpo).encode())

    monkeypatch.setattr(extraccion_llm.urllib.request, "urlopen", abrir)
    return llamadas


def prueba_solo_acepta_lugares_literales(monkeypatch):
    llamadas = _servidor_falso(
        monkeypatch,
        json.dumps(
            {
                "lugares": [
                    "Calle Ficticia y Av. Inventada",
                    "Cooperativa Ficticia 2, sector Norte",
                    "Avenida Inventada y Calle Ficticia",  # reordenado: no está en el texto
                    "SEGURA EP trabaja",
                ]
            }
        ),
    )
    r = extraer_lugares(TEXTO)
    assert r.metodo == "modelo_local"
    assert r.lugares == [
        "Calle Ficticia y Av. Inventada",
        "Cooperativa Ficticia 2, sector Norte",
        "SEGURA EP trabaja",
    ]
    assert r.descartados == ["Avenida Inventada y Calle Ficticia"]
    assert llamadas[0]["chat_template_kwargs"] == {"enable_thinking": False}
    assert llamadas[0]["temperature"] == 0


def prueba_sin_servidor_usa_reglas(monkeypatch):
    def falla(*a, **k):
        raise ConnectionRefusedError

    monkeypatch.setattr(extraccion_llm.urllib.request, "urlopen", falla)
    r = extraer_lugares("Lugar Uno\nLugar Dos; Lugar Tres")
    assert r.metodo == "regla_lineas"
    assert r.lugares == ["Lugar Uno", "Lugar Dos", "Lugar Tres"]
    assert "no disponible" in r.nota


def prueba_json_invalido_usa_reglas(monkeypatch):
    _servidor_falso(monkeypatch, "no es json")
    assert extraer_lugares("Lugar Uno").metodo == "regla_lineas"


def prueba_rechaza_servidor_remoto(monkeypatch):
    monkeypatch.setenv("GR_LLM_URL", "https://api.ejemplo.invalid/v1")
    with pytest.raises(ValueError, match="local"):
        extraccion_llm.url_servidor()


def prueba_verificar_y_reglas():
    validos, descartados = verificar(["  Calle   Ficticia y Av. Inventada ", 3], TEXTO)
    assert validos == ["Calle Ficticia y Av. Inventada"] and descartados == ["3"]
    assert separar_por_reglas("- Uno\n2) Dos\n\n• Uno") == ["Uno", "Dos"]
