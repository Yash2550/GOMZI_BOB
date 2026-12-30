@echo off
setlocal
cd /d "%~dp0"
rem Use the project's Python. Enable the picker for this interactive process only.
set "GOMZI_PHOTOSHOP_DESKTOP=1"
set "FLASK_DEBUG=0"
set "FLASK_USE_RELOADER=0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" app.py
) else if exist "venv\Scripts\python.exe" (
    "venv\Scripts\python.exe" app.py
) else (
    python app.py
)
if errorlevel 1 pause
endlocal
