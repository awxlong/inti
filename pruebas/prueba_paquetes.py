"""Paquetes para GitHub Releases: solo el sitio público y solo archivos versionados."""

from __future__ import annotations

import json
import subprocess
import zipfile
from pathlib import Path

import pytest

from guayaquil_resiliente.aplicacion.paquetes import (
    ARCHIVOS_RAIZ_HERRAMIENTA,
    construir_zip_herramienta,
    construir_zip_sitio,
    escribir_sumas,
    nombres_paquetes,
    sha256,
    version_proyecto,
)
from guayaquil_resiliente.configuracion import RAIZ


def _sitio(carpeta: Path, modo: str, ejemplos: list | None = None) -> Path:
    (carpeta / "datos").mkdir(parents=True)
    (carpeta / "index.html").write_text("<!DOCTYPE html>", "utf-8")
    (carpeta / "datos" / "datos.js").write_text(
        "window.GR_DATOS = " + json.dumps({"modo": modo}) + ";", "utf-8"
    )
    (carpeta / "datos" / "plan.js").write_text(
        "window.GR_PLAN = " + json.dumps({"modo": "real", "ejemplos": ejemplos or []}) + ";",
        "utf-8",
    )
    return carpeta


def prueba_zip_sitio_publico(tmp_path):
    sitio = _sitio(tmp_path / "s", "publicado")
    leeme = tmp_path / "LEEME.txt"
    leeme.write_text("hola", "utf-8")
    z = construir_zip_sitio(sitio, leeme, tmp_path / "dist" / "s.zip", "9.9.9")
    nombres = zipfile.ZipFile(z).namelist()
    assert "inti-sitio-9.9.9/index.html" in nombres
    assert "inti-sitio-9.9.9/LEEME.txt" in nombres
    assert "inti-sitio-9.9.9/datos/datos.js" in nombres


def prueba_zip_sitio_rechaza_borrador(tmp_path):
    sitio = _sitio(tmp_path / "s", "borrador")
    leeme = tmp_path / "LEEME.txt"
    leeme.write_text("hola", "utf-8")
    with pytest.raises(ValueError, match="publicado"):
        construir_zip_sitio(sitio, leeme, tmp_path / "s.zip", "1.0.0")


def prueba_zip_sitio_rechaza_ejemplos_de_personas(tmp_path):
    sitio = _sitio(tmp_path / "s", "publicado", ejemplos=[{"texto": "corrección"}])
    leeme = tmp_path / "LEEME.txt"
    leeme.write_text("hola", "utf-8")
    with pytest.raises(ValueError, match="ejemplos"):
        construir_zip_sitio(sitio, leeme, tmp_path / "s.zip", "1.0.0")


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=prueba", "-c", "user.email=prueba@ejemplo.org",
         *args],
        check=True, capture_output=True,
    )  # fmt: skip


def prueba_zip_herramienta_solo_versionados(tmp_path):
    repo = tmp_path / "repo"
    (repo / "datos" / "procesados").mkdir(parents=True)
    (repo / "codigo.py").write_text("x = 1\n", "utf-8")
    (repo / "lanzar.bat").write_text("@echo off\necho hola\n", "utf-8")
    (repo / ".gitattributes").write_text("*.bat text eol=crlf\n", "utf-8")
    (repo / "datos" / "borrador").mkdir()
    (repo / "datos" / "borrador" / "inamhi.png").write_bytes(b"sin licencia")
    (repo / "datos" / "procesados" / ".gitkeep").write_text("", "utf-8")
    _git(repo, "init", "-q")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "inicio")
    (repo / "datos" / "procesados" / "inventario.duckdb").write_bytes(b"privado")
    (repo / "codigo.py").write_text("x = 2  # sin confirmar\n", "utf-8")
    raiz = tmp_path / "paquete"
    raiz.mkdir()
    for n in ARCHIVOS_RAIZ_HERRAMIENTA:
        (raiz / n).write_text("lanzador\n", "utf-8")

    z = construir_zip_herramienta(repo, raiz, tmp_path / "h.zip", "1.2.3")
    with zipfile.ZipFile(z) as zf:
        nombres = zf.namelist()
        assert "inti-1.2.3/codigo.py" in nombres
        assert not any("inventario.duckdb" in n for n in nombres)
        assert not any("borrador" in n for n in nombres)  # versionado, pero excluido
        assert "inti-1.2.3/datos/procesados/.gitkeep" in nombres
        assert zf.read("inti-1.2.3/codigo.py") == b"x = 1\n"
        assert b"\r\n" in zf.read("inti-1.2.3/lanzar.bat")
        for n in ARCHIVOS_RAIZ_HERRAMIENTA:
            assert f"inti-1.2.3/{n}" in nombres
        sh = zf.getinfo("inti-1.2.3/instalar_y_abrir_linux.sh")
        assert (sh.external_attr >> 16) & 0o111


def prueba_lanzadores_del_repositorio():
    """Los lanzadores existen, el .bat usa CRLF y ninguno pide permisos de administrador."""
    for n in ARCHIVOS_RAIZ_HERRAMIENTA:
        assert (RAIZ / "paquete" / n).is_file(), n
    bat = (RAIZ / "paquete" / "instalar_y_abrir_windows.bat").read_bytes()
    assert b"\r\n" in bat and b"\n" not in bat.replace(b"\r\n", b"")
    for n in ("instalar_y_abrir_windows.bat", "instalar_y_abrir_linux.sh"):
        texto = (RAIZ / "paquete" / n).read_text("utf-8").lower()
        assert "sudo" not in texto and "runas" not in texto
        assert "preparar_datos.py" in texto and "iniciar_captura.py" in texto


def prueba_sumas_y_nombres(tmp_path):
    a = tmp_path / "a.zip"
    a.write_bytes(b"abc")
    s = escribir_sumas([a], tmp_path / "sumas.txt")
    assert s.read_text("utf-8") == f"{sha256(a)}  a.zip\n"
    assert nombres_paquetes("0.1.0")["sitio"] == "inti-sitio-0.1.0.zip"
    assert version_proyecto(RAIZ)
