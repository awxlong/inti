@echo off
rem Guayaquil Resiliente - instalacion en Windows 10/11 (64 bits). No requiere administrador.
rem Windows XP, Vista, 7 y 8 no son compatibles: Python 3.12 exige Windows 8.1 o posterior
rem (se recomienda Windows 10 22H2 o 11). En equipos antiguos, use el sitio estatico desde
rem cualquier navegador moderno o desde un telefono.
chcp 65001 >nul
cd /d "%~dp0\.."
where uv >nul 2>nul
if errorlevel 1 (
  echo Instalando uv ^(gestor de Python de Astral^)...
  powershell -ExecutionPolicy ByPass -NoProfile -Command "irm https://astral.sh/uv/install.ps1 | iex"
  set "PATH=%USERPROFILE%\.local\bin;%PATH%"
)
echo Instalando Python 3.12 y las dependencias del proyecto...
uv sync
if errorlevel 1 (
  echo ERROR: no se pudo instalar. Revise la conexion a Internet.
  pause
  exit /b 1
)
echo Listo. Use iniciar_herramienta.bat para abrir la herramienta.
pause
