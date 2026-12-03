@echo off
title Algo Trading Bot Dashboard
echo Starting Algo Trading Bot GUI Dashboard...
cd /d "%~dp0"
if exist "venv\Scripts\python.exe" (
    venv\Scripts\python.exe gui.py
) else (
    python gui.py
)
pause
