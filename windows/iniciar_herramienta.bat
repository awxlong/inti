@echo off
rem Abre la herramienta interna (revision, captura, plan de vigilancia) en el navegador.
chcp 65001 >nul
cd /d "%~dp0\.."
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set PYTHONUTF8=1
uv run python scripts\iniciar_captura.py
pause
