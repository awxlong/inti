"""Programa la actualización automática (macOS: launchd; Windows: Programador de tareas).

Uso:
    uv run python scripts/programar_actualizacion.py --instalar      # 3 veces al día
    uv run python scripts/programar_actualizacion.py --estado
    uv run python scripts/programar_actualizacion.py --desinstalar

La tarea ejecuta scripts/actualizar_todo.py a las 09:30, 14:30 y 19:30 (hora del equipo), sin
permisos de administrador. En macOS, si el equipo estaba dormido, se ejecuta al despertar. En
Linux se imprime la línea de `cron` para copiarla. Registros en datos/registros/.
"""

from __future__ import annotations

import argparse
import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

from guayaquil_resiliente.configuracion import RAIZ

ETIQUETA = "ec.guayaquilresiliente.actualizar"
RUTA_PLIST = Path.home() / "Library" / "LaunchAgents" / f"{ETIQUETA}.plist"
HORAS = [(9, 30), (14, 30), (19, 30)]


def contenido_plist(uv: str) -> dict:
    registros = RAIZ / "datos" / "registros"
    return {
        "Label": ETIQUETA,
        "ProgramArguments": [
            uv,
            "run",
            "--project",
            str(RAIZ),
            "python",
            str(RAIZ / "scripts" / "actualizar_todo.py"),
        ],
        "WorkingDirectory": str(RAIZ),
        "StartCalendarInterval": [{"Hour": h, "Minute": m} for h, m in HORAS],
        "StandardOutPath": str(registros / "launchd.log"),
        "StandardErrorPath": str(registros / "launchd.log"),
        "EnvironmentVariables": {
            "PATH": f"{Path(uv).parent}:/usr/bin:/bin:/usr/sbin:/sbin",
            "LANG": "es_EC.UTF-8",
        },
        "ProcessType": "Background",
        "LowPriorityIO": True,
    }


TAREA_WINDOWS = "GuayaquilResiliente_actualizar"


def comando_windows(uv: str) -> list[str]:
    """schtasks: diaria a las 09:30 y repetida cada 5 h durante 10 h (09:30, 14:30, 19:30)."""
    accion = f'"{uv}" run --project "{RAIZ}" python "{RAIZ / "scripts" / "actualizar_todo.py"}"'
    return ["schtasks", "/Create", "/F", "/TN", TAREA_WINDOWS, "/TR", accion, "/SC", "DAILY",
            "/ST", "09:30", "/RI", "300", "/DU", "10:01"]  # fmt: skip


def linea_cron(uv: str) -> str:
    return (f"30 9,14,19 * * * cd '{RAIZ}' && '{uv}' run python scripts/actualizar_todo.py "
            f">> '{RAIZ}/datos/registros/cron.log' 2>&1")  # fmt: skip


def _windows(args, uv: str | None) -> int:
    def correr(*c):
        return subprocess.run(list(c), capture_output=True, text=True, check=False)

    if args.instalar:
        r = correr(*comando_windows(uv))
        print(r.stdout or r.stderr)
        return r.returncode
    if args.desinstalar:
        r = correr("schtasks", "/Delete", "/F", "/TN", TAREA_WINDOWS)
    elif args.ejecutar_ahora:
        r = correr("schtasks", "/Run", "/TN", TAREA_WINDOWS)
    else:
        r = correr("schtasks", "/Query", "/TN", TAREA_WINDOWS, "/V", "/FO", "LIST")
    print(r.stdout or r.stderr)
    return r.returncode


def _launchctl(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["launchctl", *args], capture_output=True, text=True, check=False)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--instalar", action="store_true")
    g.add_argument("--desinstalar", action="store_true")
    g.add_argument("--estado", action="store_true")
    g.add_argument("--ejecutar-ahora", action="store_true", help="Lanza la tarea ya instalada.")
    args = p.parse_args(argv)
    uv = shutil.which("uv")
    if args.instalar and not uv:
        print("No se encontró «uv» en el PATH.", file=sys.stderr)
        return 1
    if sys.platform == "win32":
        return _windows(args, uv)
    if sys.platform != "darwin":
        print("En Linux, añada esta línea con `crontab -e`:")
        print(linea_cron(uv or "uv"))
        return 0
    dominio = f"gui/{os.getuid()}"
    if args.instalar:
        (RAIZ / "datos" / "registros").mkdir(parents=True, exist_ok=True)
        RUTA_PLIST.parent.mkdir(parents=True, exist_ok=True)
        _launchctl("bootout", f"{dominio}/{ETIQUETA}")
        RUTA_PLIST.write_bytes(plistlib.dumps(contenido_plist(uv)))
        r = _launchctl("bootstrap", dominio, str(RUTA_PLIST))
        if r.returncode != 0:
            print(f"launchctl no pudo cargar la tarea: {r.stderr.strip()}", file=sys.stderr)
            return 1
        horas = ", ".join(f"{h:02d}:{m:02d}" for h, m in HORAS)
        print(f"Tarea instalada ({RUTA_PLIST}). Se ejecutará a las {horas}.")
        return 0
    if args.desinstalar:
        _launchctl("bootout", f"{dominio}/{ETIQUETA}")
        RUTA_PLIST.unlink(missing_ok=True)
        print("Tarea desinstalada.")
        return 0
    if args.ejecutar_ahora:
        r = _launchctl("kickstart", "-k", f"{dominio}/{ETIQUETA}")
        print(r.stdout or r.stderr or "Tarea lanzada.")
        return r.returncode
    r = _launchctl("print", f"{dominio}/{ETIQUETA}")
    if r.returncode != 0:
        print("La tarea no está instalada.")
        return 1
    for linea in r.stdout.splitlines():
        if any(k in linea for k in ("state =", "last exit code", "runs =")):
            print(linea.strip())
    return 0


if __name__ == "__main__":
    sys.exit(main())
