"""Construye la versión pública del sitio y, con --publicar, la sube a GitHub Pages.

Solo entran registros publicables: revisados por una persona, con ubicación y de fuentes que
permiten redistribuir (ver datos/referencia/autorizaciones_redistribucion.yaml). De la marea y la
lluvia sale solo el extracto mínimo (ver `recortar_para_publicar`). Nunca publica el borrador.

Aparte, en la carpeta `demo/`, va una demostración navegable con datos reales congelados (todo el
inventario, casos reales de revisión y una respuesta real de Qwen grabada), donde nada se guarda;
ver `guayaquil_resiliente.aplicacion.exportar_demo`.

Uso:
    uv run python scripts/publicar_sitio.py             # construye datos/procesados/sitio_publico
    uv run python scripts/publicar_sitio.py --publicar   # además lo sube a la rama gh-pages

La rama `gh-pages` solo contiene el sitio construido y se reemplaza en cada publicación. Una vez,
en GitHub: Settings → Pages → «Deploy from a branch» → gh-pages / (root).
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from guayaquil_resiliente.analisis.plan_vigilancia import RUTA_PLANES
from guayaquil_resiliente.analisis.pronostico import ModeloPronostico
from guayaquil_resiliente.aplicacion import exportar_demo as demo
from guayaquil_resiliente.aplicacion.exportar_sitio import CARPETA_SITIO, exportar
from guayaquil_resiliente.aplicacion.pagina_revision import PREFIJO_ZONA, casos_destacados
from guayaquil_resiliente.configuracion import PROCESADOS, RAIZ
from guayaquil_resiliente.inventario.almacenamiento import Almacen

ARCHIVOS_ESTATICOS = [
    "index.html",
    "metodo.html",
    "plan.html",
    "app.js",
    "plan.js",
    "estilo.css",
    "logo.png",
    "favicon.png",
]
DESTINO = PROCESADOS / "sitio_publico"
RAMA = "gh-pages"


def construir(destino: Path = DESTINO) -> dict:
    if destino.exists():
        shutil.rmtree(destino)
    destino.mkdir(parents=True)
    for nombre in ARCHIVOS_ESTATICOS:
        if nombre.endswith(".html"):
            html = (CARPETA_SITIO / nombre).read_text("utf-8")
            (destino / nombre).write_text(demo.insertar_marcas(html, demo.NAV_PUBLICO), "utf-8")
        else:
            shutil.copy2(CARPETA_SITIO / nombre, destino / nombre)
    (destino / ".nojekyll").write_text("", "utf-8")  # servir tal cual, sin Jekyll
    with Almacen() as almacen:
        registros = almacen.leer()
        evaluaciones = almacen.leer_evaluaciones()
    modelo = ModeloPronostico.cargar()
    datos = exportar(
        registros,
        borrador=False,
        carpeta=destino,
        modelo=modelo,
        ruta_planes=RUTA_PLANES,
    )
    verificar(destino, {r.id_registro for r in registros if r.publicable})
    # Demostración navegable con datos reales congelados (decisión del usuario, 2026-12-29).
    destacados = casos_destacados()
    zona = next(iter(destacados.values())).removeprefix(PREFIJO_ZONA) if destacados else None
    datos["demo"] = demo.construir_demo(
        destino / "demo", registros, evaluaciones, modelo, zona, demo.leer_grabacion()
    )
    return datos


def verificar(destino: Path, ids_publicables: set[str]) -> None:
    """Última barrera antes de publicar: modo publicado y solo registros publicables."""
    texto = (destino / "datos" / "datos.js").read_text("utf-8")
    datos = json.loads(texto.removeprefix("window.GR_DATOS = ").rstrip().rstrip(";"))
    if datos["modo"] != "publicado":
        raise SystemExit("El sitio construido no está en modo publicado: no se sube.")
    ids = {r["id"] for p in datos["puntos"] for r in p["registros"]} | {
        r["id"] for r in datos["sin_ubicacion"]
    }
    if not ids <= ids_publicables:
        raise SystemExit(f"{len(ids - ids_publicables)} registros no publicables: no se sube.")
    verificar_plan(destino)


def verificar_plan(destino: Path) -> None:
    """La página de recomendaciones no lleva texto libre de personas ni historial no publicable."""
    texto = (destino / "datos" / "plan.js").read_text("utf-8")
    plan = json.loads(texto.removeprefix("window.GR_PLAN = ").rstrip().rstrip(";"))
    if plan["ejemplos"]:
        raise SystemExit("plan.js lleva ejemplos escritos por personas: no se sube.")
    if plan["modo"] == "real" and plan["tabla_frecuencias"] is not None:
        raise SystemExit("plan.js lleva la tabla de frecuencias completa: no se sube.")


def publicar(destino: Path = DESTINO) -> str:
    """Sube `destino` como único commit de la rama gh-pages del remoto `origin`."""
    url = subprocess.check_output(
        ["git", "-C", str(RAIZ), "remote", "get-url", "origin"], text=True
    ).strip()
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "pages"
        shutil.copytree(destino, repo)
        git = ["git", "-C", str(repo)]
        subprocess.run([*git, "init", "-q", "-b", RAMA], check=True)
        subprocess.run([*git, "add", "-A"], check=True)
        mensaje = (
            "Publicar sitio (solo registros revisados y redistribuibles) y demostración\n\n"
            "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
        )
        subprocess.run([*git, "commit", "-q", "-m", mensaje], check=True)
        subprocess.run([*git, "push", "-q", "--force", url, f"{RAMA}:{RAMA}"], check=True)
    return url


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--publicar", action="store_true", help=f"Sube el sitio a la rama {RAMA}.")
    args = p.parse_args(argv)
    datos = construir()
    e = datos["estadisticas"]
    print(
        f"Sitio público construido en {DESTINO.relative_to(RAIZ)}: {e['n_registros']} registros, "
        f"{e['n_puntos']} puntos; marea: {len(datos['mareas'].get('diario', []))} días."
    )
    d = datos["demo"]
    print(f"Demostración en demo/: {d['registros']} registros, {d['casos']} casos de revisión.")
    if e["n_registros"] == 0:
        print("Aviso: aún no hay registros publicables (revíselos en la herramienta interna).")
    if not args.publicar:
        print("Revise el sitio abriendo index.html de esa carpeta; para subirlo use --publicar.")
        return 0
    url = publicar()
    print(f"Subido a la rama {RAMA} de {url}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
