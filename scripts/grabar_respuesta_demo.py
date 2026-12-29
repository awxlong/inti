"""Graba UNA respuesta real de Qwen para la demostración de GitHub Pages.

La demostración (`demo/plan.html`) no ejecuta ningún modelo: muestra, junto al borrador por reglas,
una respuesta real de Qwen obtenida con las mismas condiciones y la misma lista de zonas. Este
script abre la demostración construida en un navegador, con el modo de grabación activado, pide el
borrador al Qwen local (llama-server en 127.0.0.1:8080) y guarda la respuesta tal cual en
`datos/referencia/demo_respuesta_qwen.json`.

Requisitos: Qwen encendido (ver README, «Uso diario») y el sitio construido con
`uv run python scripts/publicar_sitio.py`.

Uso:
    uv run --with playwright python scripts/grabar_respuesta_demo.py
    uv run python scripts/publicar_sitio.py   # para incluir la grabación en la demostración
"""

from __future__ import annotations

import functools
import json
import sys
import threading
from datetime import datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from guayaquil_resiliente.aplicacion.exportar_demo import RUTA_GRABACION
from guayaquil_resiliente.configuracion import PROCESADOS, ZONA_HORARIA

CARPETA = PROCESADOS / "sitio_publico"
DESCRIPCION_MODELO = "Qwen4-35B-A3B cuantizado (Q4_K_M), ejecutado en un equipo local"


def main() -> int:
    from playwright.sync_api import sync_playwright

    if not (CARPETA / "demo" / "plan.html").exists():
        print("Construya antes el sitio: uv run python scripts/publicar_sitio.py")
        return 1
    manejador = functools.partial(SimpleHTTPRequestHandler, directory=str(CARPETA))
    servidor = ThreadingHTTPServer(("127.0.0.1", 0), manejador)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{servidor.server_port}/demo/plan.html"
    try:
        with sync_playwright() as p:
            navegador = p.chromium.launch(channel="chrome")
            pagina = navegador.new_page()
            pagina.add_init_script("window.GR_GRABAR = true;")
            pagina.goto(url)
            pagina.click("#form-condiciones button[type=submit]")
            pagina.click("#generar")
            pagina.wait_for_function("window.GR_ULTIMA !== undefined", timeout=300_000)
            ultima = pagina.evaluate("window.GR_ULTIMA")
            navegador.close()
    finally:
        servidor.shutdown()
    grabacion = {
        "fecha_grabacion": datetime.now(ZONA_HORARIA).date().isoformat(),
        "modelo_descripcion": DESCRIPCION_MODELO,
        "modelo_servidor": ultima.get("modelo"),
        "contexto": ultima["contexto"],
        "instruccion_usuario": ultima["instruccion_usuario"],
        "contenido": ultima["contenido"],
    }
    RUTA_GRABACION.write_text(json.dumps(grabacion, ensure_ascii=False, indent=1) + "\n", "utf-8")
    print(f"Respuesta grabada en {RUTA_GRABACION}:")
    print(ultima["contenido"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
