"""Abre la herramienta interna de captura de boletines (Streamlit) en el navegador."""

import subprocess
import sys
from pathlib import Path

APLICACION = Path(__file__).resolve().parents[1] / "src/guayaquil_resiliente/aplicacion/captura.py"

if __name__ == "__main__":
    sys.exit(
        subprocess.call(
            [
                sys.executable,
                "-m",
                "streamlit",
                "run",
                str(APLICACION),
                "--browser.gatherUsageStats",
                "false",
                *sys.argv[1:],
            ]
        )
    )
