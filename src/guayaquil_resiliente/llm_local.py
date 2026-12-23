"""Cliente mínimo de un modelo de lenguaje LOCAL (CLAUDE.md §8.1).

Servidor compatible con la API de OpenAI (p. ej., `llama-server` con Qwen) en `GR_LLM_URL`
(por defecto http://127.0.0.1:8080/v1). Se rechazan direcciones que no sean locales: ningún
dato del proyecto se envía a terceros.
"""

from __future__ import annotations

import json
import os
import re
import urllib.request
from urllib.parse import urlparse

URL_POR_DEFECTO = "http://127.0.0.1:8080/v1"
HOSTS_LOCALES = {"127.0.0.1", "localhost", "::1", "host.docker.internal"}


class ErrorLLM(RuntimeError):
    pass


def url_servidor() -> str:
    url = os.environ.get("GR_LLM_URL", URL_POR_DEFECTO)
    if urlparse(url).hostname not in HOSTS_LOCALES:
        raise ValueError(
            "GR_LLM_URL debe apuntar a la máquina local: no se envían datos a terceros."
        )
    return url


def chat_json(
    sistema: str,
    usuario: str,
    temperatura: float = 0.0,
    max_tokens: int = 1200,
    tiempo_espera_s: float = 180,
) -> dict:
    """Pide una respuesta JSON. Lanza ErrorLLM si no hay servidor o la respuesta no es JSON."""
    cuerpo = {
        "model": os.environ.get("GR_LLM_MODELO") or "local",
        "temperature": temperatura,
        "max_tokens": max_tokens,
        "chat_template_kwargs": {"enable_thinking": False},
        "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": sistema}, {"role": "user", "content": usuario}],
    }
    try:
        peticion = urllib.request.Request(
            url_servidor().rstrip("/") + "/chat/completions",
            data=json.dumps(cuerpo).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(peticion, timeout=tiempo_espera_s) as r:
            salida = json.loads(r.read())
        contenido = salida["choices"][0]["message"]["content"]
        contenido = re.sub(r"<think>.*?</think>", "", contenido, flags=re.S).strip()
        datos = json.loads(contenido)
        if not isinstance(datos, dict):
            raise ValueError("la respuesta no es un objeto JSON")
        return datos
    except ValueError as error:
        if "GR_LLM_URL" in str(error):
            raise
        raise ErrorLLM(f"Respuesta inválida del modelo local: {error}") from error
    except Exception as error:  # noqa: BLE001 - sin servidor, tiempo agotado
        raise ErrorLLM(f"Modelo local no disponible ({type(error).__name__}).") from error
