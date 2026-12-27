"""Graba el video de demostración del README (documentacion/demo/demo.mp4 y demo.gif).

Uso (herramienta de desarrollo; no forma parte del núcleo):
    uv run python scripts/exportar_sitio.py --borrador     # sitio local con todos los datos
    uv run --with playwright python scripts/grabar_demo.py [--salida carpeta] [--sin-modelo]

Recorre, con rótulos en pantalla: el sitio (mapa, ficha, vista por evento, pleamares), la página
«Recomendaciones (experimental)» (lluvia de ejemplo, lista de zonas, dos borradores a ciegas
—reglas y Qwen local si está encendido—, evaluación, resultado después del evento y
aprendizaje), «Datos y método», y la herramienta interna (revisión «Por lugar» del caso Chongón
y «Lo que el mapa estático no marca»). La espera del modelo se acelera en el video final.

Necesita Google Chrome y ffmpeg. Nada de lo que se hace en el video se guarda: las evaluaciones
viven en un navegador temporal y en la herramienta interna no se aprueba ningún registro.
El video muestra datos de capas de SEGURA EP sin licencia de redistribución: no subirlo a un
repositorio público sin autorización (ver README).
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PUERTO = 8599
ANCHO, ALTO = 1280, 760
FECHA_EJEMPLO = "2026-12-22"  # fecha pasada: permite mostrar «Después del evento»

CSS = """
#demo-rotulo{position:fixed;left:0;right:0;bottom:0;z-index:999999;background:rgba(15,23,42,.93);
color:#fff;font:600 21px/1.35 system-ui,-apple-system,Segoe UI,sans-serif;padding:14px 26px;
text-align:center}
#demo-rotulo small{display:block;font-weight:400;font-size:15px;opacity:.85;margin-top:3px}
"""


class Grabacion:
    def __init__(self, page):
        self.page = page
        self.t0 = time.monotonic()
        self.rapidos: list[tuple[float, float]] = []  # tramos que se aceleran en el video

    def ahora(self) -> float:
        return time.monotonic() - self.t0

    def rotulo(self, texto: str, detalle: str = "") -> None:
        self.page.evaluate(
            """([css, t, d]) => {
              if (!document.getElementById('demo-css')) {
                const s = document.createElement('style'); s.id = 'demo-css'; s.textContent = css;
                document.head.appendChild(s);
              }
              let r = document.getElementById('demo-rotulo');
              if (!r) { r = document.createElement('div'); r.id = 'demo-rotulo';
                        document.body.appendChild(r); }
              r.innerHTML = t + (d ? '<small>' + d + '</small>' : '');
            }""",
            [CSS, texto, detalle],
        )

    def ver(self, selector: str, segundos: float = 0.0) -> None:
        self.page.locator(selector).first.scroll_into_view_if_needed()
        self.page.evaluate("window.scrollBy(0, -20)")
        time.sleep(segundos)


def modelo_encendido(url: str = "http://127.0.0.1:8080/health") -> bool:
    try:
        with urllib.request.urlopen(url, timeout=3) as r:  # noqa: S310 - solo localhost
            return r.status == 200
    except OSError:
        return False


def tramo_sitio(g: Grabacion) -> None:
    page = g.page
    page.goto((RAIZ / "sitio" / "index.html").as_uri())
    page.wait_for_selector(".leaflet-interactive", timeout=30000)
    time.sleep(1)
    g.rotulo(
        "Inti: inventario abierto y fechado de anegaciones en Guayaquil",
        "Fase experimental. Sitio estático, sin servidor. Borrador local: registros en revisión.",
    )
    time.sleep(5)
    marcadores = page.locator("path.leaflet-interactive")
    n = marcadores.count()
    for i in (n // 2, n // 3, n // 4, 1, 0):
        caja = marcadores.nth(i).bounding_box()
        if caja:
            page.mouse.click(caja["x"] + caja["width"] / 2, caja["y"] + caja["height"] / 2)
            time.sleep(0.8)
            if "Seleccione un punto" not in page.locator("#ficha").inner_text():
                break
    g.rotulo(
        "Cada punto: fecha, institución que informa, enlace a la fuente y precisión",
        "«No reportado» no significa «no anegado».",
    )
    g.ver("#ficha", 5)
    sel = page.locator("#selector-dia")
    if sel.locator("option").count() > 3:
        sel.select_option(index=2)
    g.rotulo(
        "Vista por evento: lugares reportados, lluvia y curva de marea del día",
        "Marea predicha INOCAR (Guayaquil-Río) · lluvia INAMHI / NASA IMERG ≈10 km",
    )
    g.ver("#eventos", 6)
    g.rotulo(
        "Calendario de pleamares altas de las próximas semanas",
        "Las mareas se predicen con años de antelación: el insumo más fiable.",
    )
    g.ver("#mareas", 5)


def tramo_recomendaciones(g: Grabacion, con_modelo: bool) -> None:
    page = g.page
    page.goto((RAIZ / "sitio" / "plan.html").as_uri())
    page.wait_for_selector("#form-condiciones")
    g.rotulo(
        "Nueva página: recomendaciones EXPERIMENTALES",
        "Cada borrador lleva el sello «RECOMENDACIÓN EXPERIMENTAL». No es una alerta.",
    )
    time.sleep(5)
    page.fill("#c-fecha", FECHA_EJEMPLO)
    page.dispatch_event("#c-fecha", "change")
    page.fill("#c-lluvia", "45")
    page.fill("#c-fuente", "https://www.inamhi.gob.ec/ (ejemplo para la demostración)")
    g.rotulo(
        "1 · Condiciones: lluvia del pronóstico oficial (aquí, 45 mm de ejemplo)",
        "La pleamar del INOCAR se completa sola para esa fecha.",
    )
    g.ver("#condiciones", 5)
    page.get_by_role("button", name="Ordenar zonas").click()
    time.sleep(1)
    g.rotulo(
        "Zonas ordenadas por el modelo entrenado, con evidencia «a de b días»",
        "Regresión logística validada con división temporal; sin porcentajes.",
    )
    g.ver("#lista-zonas", 7)

    page.locator(".config-llm summary").click()
    page.click("#llm-probar")
    g.rotulo(
        "2 · Dos borradores a ciegas: reglas y modelo de lenguaje LOCAL (Qwen)",
        "El modelo corre en este equipo (127.0.0.1): nada sale a terceros.",
    )
    g.ver("#borradores", 4)
    inicio = g.ahora()
    page.click("#generar")
    page.locator("#par .borrador").first.wait_for(timeout=300000)
    if con_modelo:
        page.wait_for_function(
            "document.querySelectorAll('#par .borrador').length >= 2", timeout=300000
        )
    g.rapidos.append((inicio + 1.5, g.ahora()))
    g.rotulo(
        "Solo acciones de un catálogo cerrado y zonas de la lista",
        "Un filtro quita lo inventado y términos como «evacuar», alertas o rutas.",
    )
    g.ver("#par", 8)
    page.locator("#par .borrador").nth(1 if con_modelo else 0).scroll_into_view_if_needed()
    time.sleep(6)

    page.check('input[name="preferido"][value="A"]')
    for sel in page.locator("#criterios select").all():
        sel.select_option("4")
    g.rotulo(
        "La persona elige, califica y puede corregir el texto",
        "Al guardar se revela qué borrador era de Qwen (comparación a ciegas).",
    )
    g.ver("#form-evaluacion", 5)
    page.get_by_role("button", name="Guardar evaluación").click()
    time.sleep(1)
    g.ver("#e-nota", 4)

    form = page.locator("#lista-despues form").first
    for sel in form.locator("select").all()[:4]:
        sel.select_option("si")
    casillas = form.locator('input[name="zona"]')
    if casillas.count():
        casillas.first.check()
    form.locator('input[name="comentario"]').fill("boletín de SEGURA EP, 18:00 (ejemplo)")
    g.rotulo(
        "3 · Después del evento: qué se hizo, qué sirvió y qué zonas se anegaron",
        "Con la fuente que lo informa.",
    )
    g.ver("#despues", 6)
    form.get_by_role("button", name="Guardar resultado").click()
    time.sleep(1)
    g.rotulo(
        "4 · Aprendizaje: la valoración de cada acción cambia con cada evaluación",
        "Cada semana se exportan pares de preferencia para ajustar Qwen (ajuste manual).",
    )
    g.ver("#aprendizaje", 8)

    page.goto((RAIZ / "sitio" / "metodo.html").as_uri() + "#recomendaciones")
    time.sleep(1)
    g.rotulo(
        "«Datos y método» explica cómo funcionan y qué no son",
        "Fuentes, licencias, sesgos y límites, en la misma página pública.",
    )
    g.ver("#recomendaciones", 6)


def streamlit_listo(page) -> None:
    page.wait_for_selector("[data-testid='stSidebar']", timeout=90000)
    time.sleep(3)
    page.mouse.move(ANCHO * 0.65, ALTO * 0.5)  # la rueda desplaza el contenido, no la barra lateral


def tramo_herramienta(g: Grabacion) -> None:
    page = g.page
    page.goto(f"http://localhost:{PUERTO}")
    streamlit_listo(page)
    g.rotulo(
        "Herramienta interna: verificación automática + revisión humana",
        "Solo los registros dudosos piden decisión; la herramienta nunca aprueba sola.",
    )
    time.sleep(6)
    page.get_by_role("tab", name="Por lugar").click()
    time.sleep(2)
    g.rotulo(
        "Pestaña «Por lugar»: botones para los casos citados en el README",
        "Chongón, Colibrí 2 ya fue revisado por una persona: no queda pendiente.",
    )
    boton = page.get_by_role("button", name="Colibri")
    if boton.count():
        boton.first.click()
        time.sleep(7)
    page.get_by_role("tab", name="Uno a uno").click()
    time.sleep(2)
    g.rotulo(
        "«Uno a uno»: cada caso dudoso, con su motivo y una sugerencia razonada",
        "La persona decide; la herramienta nunca aprueba sola.",
    )
    page.mouse.wheel(0, 400)
    time.sleep(8)
    g.rotulo(
        "Lo que el mapa estático no marca",
        "Reportes 2024–2026 fuera del mapa de vulnerabilidad de 2023.",
    )
    page.get_by_text("Lo que el mapa estático no marca").first.click()
    streamlit_listo(page)
    time.sleep(7)
    page.mouse.wheel(0, 600)
    g.rotulo(
        "El modelo, ajustado solo con datos hasta 2023, puso en su lista diaria 30 de 73",
        "Dentro del mapa: 13 de 68. Ejemplo: Chongón, Colibrí 2 (detalles en el README).",
    )
    time.sleep(9)
    page.mouse.wheel(0, 700)
    time.sleep(6)
    g.rotulo(
        "Herramienta experimental de apoyo. No es una alerta oficial.",
        "En emergencias llame al 911.",
    )
    time.sleep(4)


def montar_video(webm: Path, rapidos: list[tuple[float, float]], salida: Path) -> None:
    """MP4 (H.264) con los tramos de espera acelerados ×12, y GIF ligero para el README."""
    cortes, filtros, t = [], [], 0.0
    for a, b in rapidos:
        cortes.append((t, a, 1))
        cortes.append((a, b, 12))
        t = b
    cortes.append((t, None, 1))
    for i, (a, b, f) in enumerate(cortes):
        fin = f":end={b}" if b is not None else ""
        filtros.append(f"[0:v]trim=start={a}{fin},setpts=(PTS-STARTPTS)/{f}[v{i}]")
    union = "".join(f"[v{i}]" for i in range(len(cortes)))
    filtro = ";".join(filtros) + f";{union}concat=n={len(cortes)}:v=1:a=0,fps=25,format=yuv420p[v]"
    mp4 = salida / "demo.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-i", str(webm), "-filter_complex", filtro, "-map", "[v]",
         "-c:v", "libx264", "-preset", "slow", "-crf", "28", "-movflags", "+faststart", str(mp4)],
        check=True,
    )  # fmt: skip
    paleta = salida / "paleta.png"
    escala = "fps=5,scale=820:-1:flags=lanczos"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(mp4), "-vf",
                    f"{escala},palettegen=max_colors=96", str(paleta)], check=True)  # fmt: skip
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-i", str(mp4), "-i", str(paleta), "-lavfi",
         f"{escala}[x];[x][1:v]paletteuse=dither=bayer:bayer_scale=4", str(salida / "demo.gif")],
        check=True,
    )  # fmt: skip
    paleta.unlink()


def main(argv: list[str] | None = None) -> int:
    from playwright.sync_api import sync_playwright

    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--salida", type=Path, default=RAIZ / "documentacion" / "demo")
    p.add_argument("--sin-modelo", action="store_true", help="No esperar el borrador de Qwen.")
    args = p.parse_args(argv)
    if shutil.which("ffmpeg") is None:
        raise SystemExit("Falta ffmpeg (brew install ffmpeg).")
    con_modelo = not args.sin_modelo and modelo_encendido()
    print("Qwen:", "encendido" if con_modelo else "apagado (solo borrador por reglas)")
    crudo = args.salida / "crudo"
    crudo.mkdir(parents=True, exist_ok=True)

    proc = subprocess.Popen(
        [sys.executable, "-m", "streamlit", "run", "src/guayaquil_resiliente/aplicacion/captura.py",
         "--server.headless=true", f"--server.port={PUERTO}", "--browser.gatherUsageStats=false"],
        cwd=RAIZ, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )  # fmt: skip
    try:
        with sync_playwright() as pw:
            nav = pw.chromium.launch(channel="chrome", headless=True)
            ctx = nav.new_context(
                viewport={"width": ANCHO, "height": ALTO}, locale="es-EC",
                record_video_dir=str(crudo), record_video_size={"width": ANCHO, "height": ALTO},
            )  # fmt: skip
            page = ctx.new_page()
            g = Grabacion(page)
            tramo_sitio(g)
            tramo_recomendaciones(g, con_modelo)
            tramo_herramienta(g)
            webm = Path(page.video.path())
            ctx.close()
            nav.close()
    finally:
        proc.terminate()
    montar_video(webm, g.rapidos, args.salida)
    shutil.rmtree(crudo)
    print(f"Listo: {args.salida / 'demo.mp4'} y demo.gif (esperas aceleradas: {g.rapidos})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
