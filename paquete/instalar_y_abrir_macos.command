#!/bin/sh
# Inti: instalar (la primera vez) y abrir la herramienta interna.
cd "$(dirname "$0")" || exit 1
export PATH="$HOME/.local/bin:$PATH"
if ! command -v uv >/dev/null 2>&1; then
  echo "Instalando uv (gestor de Python de Astral)..."
  curl -LsSf https://astral.sh/uv/install.sh | sh || exit 1
fi
echo "Preparando Python 3.12 y las dependencias (solo tarda la primera vez)..."
uv sync --frozen --no-dev || { echo "ERROR: no se pudo instalar. Revise la conexión a Internet."; exit 1; }
if [ ! -f datos/procesados/inventario.duckdb ]; then
  echo "Primer uso: se descargarán los datos públicos (30 a 40 minutos)."
  uv run --no-sync python scripts/preparar_datos.py
fi
echo "Abriendo la herramienta en http://localhost:8501 (Ctrl+C para cerrarla)."
uv run --no-sync python scripts/iniciar_captura.py
