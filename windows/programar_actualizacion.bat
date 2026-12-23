@echo off
rem Programa la actualizacion automatica a las 09:30, 14:30 y 19:30 (Programador de tareas).
chcp 65001 >nul
cd /d "%~dp0\.."
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
uv run python scripts\programar_actualizacion.py --instalar
pause
