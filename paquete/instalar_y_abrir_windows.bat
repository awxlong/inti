@echo off
rem Inti - instalar (la primera vez) y abrir la herramienta interna.
rem Windows 10/11 de 64 bits. No requiere administrador. Windows XP, Vista, 7 y 8 no pueden
rem ejecutar Python 3.12: en esos equipos use el "sitio portatil" (otro archivo de la version).
chcp 65001 >nul
cd /d "%~dp0"
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set PYTHONUTF8=1
where uv >nul 2>nul
if errorlevel 1 (
  echo Instalando uv ^(gestor de Python de Astral^)...
  powershell -ExecutionPolicy ByPass -NoProfile -Command "irm https://astral.sh/uv/install.ps1 | iex"
)
echo Preparando Python 3.12 y las dependencias ^(solo tarda la primera vez^)...
uv sync --frozen --no-dev
if errorlevel 1 (
  echo ERROR: no se pudo instalar. Revise la conexion a Internet y vuelva a intentarlo.
  pause
  exit /b 1
)
if not exist "datos\procesados\inventario.duckdb" (
  echo.
  echo Primer uso: se descargaran los datos publicos ^(30 a 40 minutos^).
  echo Puede dejar esta ventana abierta y seguir usando el equipo.
  uv run --no-sync python scripts\preparar_datos.py
)
echo Abriendo la herramienta en el navegador ^(http://localhost:8501^). Para cerrarla, cierre esta ventana.
uv run --no-sync python scripts\iniciar_captura.py
pause
