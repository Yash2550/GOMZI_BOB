@echo off
setlocal
pushd "%~dp0" || exit /b 1
echo GOMZI Design Studio - Vector V4
if not exist "static\studio-release.json" goto wrong_version
findstr /C:"vector-4" "static\studio-release.json" >nul || goto wrong_version
findstr /C:"vectorCommandRibbon" "templates\index.html" >nul || goto wrong_version
if not exist "static\js\studio_vector_ops.js" goto wrong_version
if not exist "static\js\studio_vector.js" goto wrong_version
if not "%PORT%"=="" goto port_ready
set "PORT=5051"
:port_ready
set "PYTHON_EXE=python"
if exist ".venv\Scripts\python.exe" set "PYTHON_EXE=.venv\Scripts\python.exe"
if exist "venv\Scripts\python.exe" set "PYTHON_EXE=venv\Scripts\python.exe"
if defined GOMZI_PYTHON set "PYTHON_EXE=%GOMZI_PYTHON%"
echo Python: "%PYTHON_EXE%"
"%PYTHON_EXE%" -c "import flask; import flask_login; import flask_sqlalchemy" >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Project dependencies are missing in this Python environment.
    echo Install the repository requirements in your project environment first.
    popd
    exit /b 1
)
git rev-parse --short HEAD 2>nul
echo Opening the server at http://127.0.0.1:%PORT% ^(old port 5050 is not stopped^)
"%PYTHON_EXE%" app.py
set "SERVER_RESULT=%ERRORLEVEL%"
popd
exit /b %SERVER_RESULT%
:wrong_version
echo [ERROR] This folder does not contain Vector Studio V4.
echo Fetch the recovery/design-studio-vector branch and launch this file from that checkout.
popd
exit /b 1
