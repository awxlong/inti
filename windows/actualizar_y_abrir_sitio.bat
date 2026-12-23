@echo off
rem Descarga lo nuevo (INAMHI, INOCAR, SEGURA EP, IMERG), regenera el sitio y lo abre.
chcp 65001 >nul
cd /d "%~dp0\.."
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set PYTHONUTF8=1
uv run python scripts\actualizar_todo.py --sin-aviso
start "" "sitio\index.html"
