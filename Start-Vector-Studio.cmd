@echo off
setlocal
pushd "%~dp0" || exit /b 1
echo GOMZI Design Studio - Graphite V7.3.1
if not exist "static\studio-release.json" goto wrong_version
findstr /C:"vector-7.3.1" "static\studio-release.json" >nul || goto wrong_version
findstr /C:"vectorCommandRibbon" "templates\index.html" >nul || goto wrong_version
if not exist "static\js\studio_vector_workspace.js" goto wrong_version
if not exist "static\js\studio_vector_ops.js" goto wrong_version
if not exist "static\js\studio_vector.js" goto wrong_version
rem Both studios use the existing server and the same single port.
set "PORT=5050"
set "PYTHON_EXE=python"
if exist "NEWWWW - Copy - Copy\venv\Scripts\python.exe" set "PYTHON_EXE=NEWWWW - Copy - Copy\venv\Scripts\python.exe"
if exist "venv\Scripts\python.exe" set "PYTHON_EXE=venv\Scripts\python.exe"
if exist ".venv\Scripts\python.exe" set "PYTHON_EXE=.venv\Scripts\python.exe"
if defined GOMZI_PYTHON set "PYTHON_EXE=%GOMZI_PYTHON%"
echo Project folder: "%CD%"
echo Python: "%PYTHON_EXE%"
"%PYTHON_EXE%" verify_studio_release.py
if errorlevel 1 (
    echo [ERROR] Mixed or incomplete Studio frontend/backend files. Preserve local changes and update the recovery branch before launching.
    popd
    exit /b 1
)
"%PYTHON_EXE%" -c "import flask, flask_login, flask_sqlalchemy, flask_wtf, flask_limiter, authlib"
if errorlevel 1 (
    echo [ERROR] Missing project dependencies. Use the listed Python environment and install requirements.
    popd
    exit /b 1
)
rem Do not kill a running process automatically. Explain exactly why the old UI remains.
powershell -NoProfile -Command "$p=Get-NetTCPConnection -LocalPort 5050 -State Listen -ErrorAction SilentlyContinue; if($p){ foreach($i in $p){Write-Host ('Port 5050 occupied by PID ' + $i.OwningProcess)}; exit 1 }"
if errorlevel 1 (
    echo [ERROR] Port 5050 is already in use. Stop the previous GOMZI server from its terminal with Ctrl+C and rerun.
    echo No process was stopped automatically.
    popd
    exit /b 1
)
git rev-parse --short HEAD 2>nul
echo Opening unified Design Studio and Photo Studio at http://127.0.0.1:5050
echo Verify release: http://127.0.0.1:5050/static/studio-release.json
"%PYTHON_EXE%" app.py
set "SERVER_RESULT=%ERRORLEVEL%"
popd
exit /b %SERVER_RESULT%
:wrong_version
echo [ERROR] This folder does not contain Design Studio V7.
echo Fetch the recovery/design-studio-vector branch and launch this file from that checkout.
popd
exit /b 1
