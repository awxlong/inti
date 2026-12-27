"""Paquetes descargables para GitHub Releases.

Se construyen dos archivos ZIP, más un archivo de sumas SHA-256:

- **Sitio portátil** (`guayaquil-resiliente-sitio-<versión>.zip`): la versión *pública* del sitio
  (solo registros revisados y redistribuibles). Se descomprime y se abre `index.html` con doble
  clic, sin instalar nada. Sirve en cualquier equipo con un navegador moderno.
- **Herramienta** (`guayaquil-resiliente-<versión>.zip`): el código de una versión confirmada en
  Git (`git archive`), sin datos, con lanzadores de doble clic en la raíz para Windows, macOS y
  Linux. En el primer uso instala `uv`, Python 3.12 y las dependencias, y descarga los datos
  públicos.

Ningún paquete lleva datos sin licencia de redistribución: el sitio pasa por las mismas
verificaciones que `publicar_sitio.py` y la herramienta solo contiene archivos versionados.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
import tomllib
import zipfile
from pathlib import Path

NOMBRE = "inti"
# Lanzadores y LEEME que van en la raíz del paquete de la herramienta (están en paquete/).
ARCHIVOS_RAIZ_HERRAMIENTA = [
    "LEEME.txt",
    "instalar_y_abrir_windows.bat",
    "instalar_y_abrir_macos.command",
    "instalar_y_abrir_linux.sh",
]
EJECUTABLES = {"instalar_y_abrir_macos.command", "instalar_y_abrir_linux.sh"}
# Nunca entran en el paquete de la herramienta, aunque estén versionados (doble barrera junto a
# `export-ignore` en .gitattributes): datos sin licencia de redistribución y derivados de ellos.
EXCLUIDOS_HERRAMIENTA = (
    "datos/borrador/",
    "datos/originales/",
    "datos/procesados/",
    "documentacion/demo/",
    "sitio/datos/",
    "sitio/descargas/",
)
CONSERVADOS = (".gitkeep",)


def excluido(ruta_relativa: str) -> bool:
    if ruta_relativa.endswith(CONSERVADOS):
        return False
    return ruta_relativa.startswith(EXCLUIDOS_HERRAMIENTA) or ruta_relativa.endswith(".env")


def version_proyecto(raiz: Path) -> str:
    with (raiz / "pyproject.toml").open("rb") as f:
        return tomllib.load(f)["project"]["version"]


def nombres_paquetes(version: str) -> dict[str, str]:
    return {
        "sitio": f"{NOMBRE}-sitio-{version}.zip",
        "herramienta": f"{NOMBRE}-{version}.zip",
        "sumas": f"{NOMBRE}-{version}-SHA256SUMS.txt",
    }


def _leer_js(ruta: Path, prefijo: str) -> dict:
    texto = ruta.read_text("utf-8")
    return json.loads(texto.removeprefix(prefijo).rstrip().rstrip(";"))


def verificar_sitio_publico(carpeta: Path) -> None:
    """Rechaza un sitio que no sea la versión pública (por ejemplo, el borrador local)."""
    if not (carpeta / "index.html").is_file():
        raise ValueError(f"No hay index.html en {carpeta}: construya antes el sitio público.")
    datos = _leer_js(carpeta / "datos" / "datos.js", "window.GR_DATOS = ")
    if datos.get("modo") != "publicado":
        raise ValueError(
            "El sitio no está en modo «publicado» (¿es el borrador?): no se empaqueta."
        )
    plan_js = carpeta / "datos" / "plan.js"
    if plan_js.is_file():
        plan = _leer_js(plan_js, "window.GR_PLAN = ")
        if plan.get("ejemplos"):
            raise ValueError("plan.js lleva ejemplos escritos por personas: no se empaqueta.")


def _escribir_zip(zf: zipfile.ZipFile, ruta: Path, nombre: str, ejecutable: bool = False) -> None:
    info = zipfile.ZipInfo.from_file(ruta, nombre)
    info.compress_type = zipfile.ZIP_DEFLATED
    if ejecutable:
        info.external_attr = (0o100755 & 0xFFFF) << 16
    zf.writestr(info, ruta.read_bytes())


def construir_zip_sitio(carpeta_sitio: Path, leeme: Path, destino: Path, version: str) -> Path:
    """Empaqueta el sitio público ya construido en una carpeta raíz con nombre y versión."""
    verificar_sitio_publico(carpeta_sitio)
    raiz_zip = f"{NOMBRE}-sitio-{version}"
    destino.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destino, "w") as zf:
        _escribir_zip(zf, leeme, f"{raiz_zip}/LEEME.txt")
        for ruta in sorted(carpeta_sitio.rglob("*")):
            if ruta.is_file():
                _escribir_zip(zf, ruta, f"{raiz_zip}/{ruta.relative_to(carpeta_sitio).as_posix()}")
    return destino


def cambios_sin_confirmar(raiz: Path) -> list[str]:
    salida = subprocess.check_output(
        ["git", "-C", str(raiz), "status", "--porcelain", "--untracked-files=no"], text=True
    )
    return [linea for linea in salida.splitlines() if linea.strip()]


def construir_zip_herramienta(
    raiz: Path, carpeta_raiz: Path, destino: Path, version: str, ref: str = "HEAD"
) -> Path:
    """Código de `ref` (solo archivos versionados) más los lanzadores de `carpeta_raiz`.

    `git archive` aplica `.gitattributes`, así que los .bat salen con fin de línea CRLF.
    """
    prefijo = f"{NOMBRE}-{version}"
    destino.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) / "base.zip"
        subprocess.run(
            ["git", "-C", str(raiz), "archive", "--format=zip", f"--prefix={prefijo}/",
             "-o", str(base), ref],
            check=True,
        )  # fmt: skip
        with zipfile.ZipFile(base) as origen, zipfile.ZipFile(destino, "w") as zf:
            for info in origen.infolist():
                if excluido(info.filename.removeprefix(f"{prefijo}/")):
                    continue
                zf.writestr(info, origen.read(info), compress_type=zipfile.ZIP_DEFLATED)
            for nombre in ARCHIVOS_RAIZ_HERRAMIENTA:
                ruta = carpeta_raiz / nombre
                if not ruta.is_file():
                    raise FileNotFoundError(f"Falta {ruta}")
                _escribir_zip(zf, ruta, f"{prefijo}/{nombre}", ejecutable=nombre in EJECUTABLES)
    return destino


def sha256(ruta: Path) -> str:
    h = hashlib.sha256()
    with ruta.open("rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def escribir_sumas(archivos: list[Path], destino: Path) -> Path:
    lineas = [f"{sha256(a)}  {a.name}" for a in archivos]
    destino.write_text("\n".join(lineas) + "\n", "utf-8")
    return destino
