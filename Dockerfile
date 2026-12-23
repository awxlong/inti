# Guayaquil Resiliente: herramienta interna de revisión, captura y plan de vigilancia.
# Funciona igual en Windows 10/11 (Docker Desktop con WSL 2), macOS y Linux.
#
#   docker compose up --build        → http://localhost:8501 (herramienta) y :8000 (sitio)
#
# Los datos NO van dentro de la imagen: la carpeta datos/ se monta desde el equipo anfitrión.
FROM python:3.12-slim

ENV PYTHONUTF8=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    TZ=America/Guayaquil

COPY --from=ghcr.io/astral-sh/uv:0.14 /uv /uvx /usr/local/bin/

WORKDIR /app
# Primero solo las dependencias (capa reutilizable entre cambios de código).
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src ./src
COPY scripts ./scripts
COPY sitio ./sitio
COPY datos/referencia/alias_toponimos.yaml datos/referencia/acciones_vigilancia.yaml ./datos/referencia/
COPY datos/catalogo_fuentes.yaml ./datos/
RUN uv sync --frozen --no-dev

EXPOSE 8501 8000
CMD ["uv", "run", "--no-sync", "streamlit", "run", "src/guayaquil_resiliente/aplicacion/captura.py", \
     "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true", \
     "--browser.gatherUsageStats=false"]
