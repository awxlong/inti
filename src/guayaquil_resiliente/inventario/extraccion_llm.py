"""Extracción de lugares de un boletín con un modelo de lenguaje **local** (CLAUDE.md §8.1).

Regla (la misma que usa el proyecto autoecg con Qwen): el modelo solo propone; cada lugar que
devuelve debe aparecer **literalmente** en el texto del boletín. Lo que no aparece se descarta y
se informa. Si no hay servidor, o la respuesta no es válida, se usa una regla simple (una línea o
un «;» por lugar). Siempre revisa una persona antes de guardar.

Servidor: cualquier API compatible con OpenAI en la máquina local, p. ej.:
    llama-server -m ~/Library/Caches/llama.cpp/qwen4/Qwen4-35B-A3B-Q4_K_M-00001-of-00003.gguf \\
        --spec-type draft-mtp -md ~/Library/Caches/llama.cpp/qwen4/mtp-Qwen4-35B-A3B-Q8_0.gguf \\
        --port 8080 -c 8192
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.request
from dataclasses import dataclass, field
from urllib.parse import urlparse

URL_POR_DEFECTO = "http://127.0.0.1:8080/v1"
HOSTS_LOCALES = {"127.0.0.1", "localhost", "::1", "host.docker.internal"}  # Docker → anfitrión

SISTEMA = """Extraes lugares de boletines sobre anegaciones en Guayaquil.
Devuelve SOLO JSON: {"lugares": ["...", "..."]}.
Reglas:
- Cada lugar debe copiarse EXACTAMENTE como aparece en el texto (mismas letras, abreviaturas y
  tildes). No corrijas, no completes, no traduzcas, no unas fragmentos separados.
- Un lugar es una intersección, un tramo de vía, un sector, barrio, cooperativa o urbanización
  donde la fuente reporta agua acumulada o anegación.
- Incluye la referencia de sector si va pegada al lugar (p. ej., «Calle X y la Y, sector Z»).
- No incluyas instituciones, números de teléfono, cuentas de redes sociales, nombres de
  personas, recomendaciones ni lugares mencionados por otro motivo.
- Si no hay lugares, devuelve {"lugares": []}."""


@dataclass
class ResultadoExtraccion:
    lugares: list[str]
    metodo: str  # "modelo_local" | "regla_lineas"
    descartados: list[str] = field(default_factory=list)  # propuestos pero no están en el texto
    nota: str | None = None
    segundos: float | None = None


def _normalizar(texto: str) -> str:
    return " ".join(texto.split())


def separar_por_reglas(texto: str) -> list[str]:
    """Una línea o un «;» por lugar; quita viñetas y espacios."""
    partes = re.split(r"[\n;]+", texto or "")
    lugares = []
    for p in partes:
        p = re.sub(r"^\s*(?:[-•*·]|\d+[.)])\s*", "", p).strip(" .")
        if p and p not in lugares:
            lugares.append(p)
    return lugares


def verificar(propuestos: list, texto: str) -> tuple[list[str], list[str]]:
    """Separa los lugares que aparecen literalmente en el texto de los que no."""
    base = _normalizar(texto)
    validos, descartados = [], []
    for p in propuestos:
        if not isinstance(p, str):
            descartados.append(repr(p))
            continue
        lugar = _normalizar(p).strip(" .,;")
        if lugar and lugar in base and lugar not in validos:
            validos.append(lugar)
        elif lugar:
            descartados.append(lugar)
    return validos, descartados


def url_servidor() -> str:
    url = os.environ.get("GR_LLM_URL", URL_POR_DEFECTO)
    if urlparse(url).hostname not in HOSTS_LOCALES:
        raise ValueError(
            "GR_LLM_URL debe apuntar a la máquina local: los boletines no se envían a terceros."
        )
    return url


def extraer_lugares(texto: str, tiempo_espera_s: float = 120) -> ResultadoExtraccion:
    if not (texto or "").strip():
        return ResultadoExtraccion([], "regla_lineas", nota="Texto vacío.")
    respaldo = ResultadoExtraccion(separar_por_reglas(texto), "regla_lineas")
    cuerpo = {
        "model": os.environ.get("GR_LLM_MODELO") or "local",
        "temperature": 0,
        "max_tokens": 800,
        "chat_template_kwargs": {"enable_thinking": False},
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SISTEMA},
            {"role": "user", "content": "TEXTO DEL BOLETÍN:\n" + texto},
        ],
    }
    inicio = time.time()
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
        propuestos = json.loads(contenido)["lugares"]
        if not isinstance(propuestos, list):
            raise ValueError("«lugares» no es una lista")
    except Exception as error:  # noqa: BLE001 - sin servidor, tiempo agotado, JSON inválido
        respaldo.nota = (f"Modelo local no disponible ({type(error).__name__}); se separó el texto "
                         "por líneas.")  # fmt: skip
        return respaldo
    validos, descartados = verificar(propuestos, texto)
    nota = None
    if descartados:
        nota = (f"Se descartaron {len(descartados)} lugares propuestos por el modelo que no "
                "aparecen literalmente en el texto.")  # fmt: skip
    return ResultadoExtraccion(validos, "modelo_local", descartados, nota,
                               round(time.time() - inicio, 1))  # fmt: skip
