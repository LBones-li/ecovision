@echo off
setlocal enabledelayedexpansion
REM ================================================================
REM  WasteApp CPU build script (Windows)
REM
REM  REQUIREMENT: Python 3.12 must be installed.
REM    torch 2.5.1 has no wheels for Python 3.13 / 3.14.
REM    Install it with:   winget install Python.Python.3.12
REM
REM  Python 3.12 is located in this order:
REM    1) %%PY312%%  environment variable
REM    2) conda env build-py312  (zero-pollution isolated env, preferred)
REM    3) py -3.12  (Python launcher)
REM    4) python  (falls back, then version is checked)
REM
REM  Output: backend\packaging\dist\WasteApp\
REM  Before shipping, delete the data\ folder inside it.
REM ================================================================

set "ROOT=%~dp0..\.."
set "VENV=Y:\build\wc-venv"

REM ---------- locate a Python executable ----------
REM  Order: PY312 env var -> conda env build-py312 -> py -3.12 -> python
set "PY="
if defined PY312 (
    set "PY=%PY312%"
) else (
    if exist "D:\Anaconda\envs\build-py312\python.exe" set "PY=D:\Anaconda\envs\build-py312\python.exe"
)
if not defined PY (
    for /f "delims=" %%i in ('py -3.12 -c "import sys;print(sys.executable)" 2^>nul') do set "PY=%%i"
)
if not defined PY (
    where python >nul 2>&1 && set "PY=python"
)
if not defined PY (
    echo [ERROR] No Python found on this machine.
    echo   Install Python 3.12 first:
    echo     winget install Python.Python.3.12
    pause
    exit /b 1
)

REM ---------- verify it is Python 3.12 ----------
"%PY%" -c "import sys; assert sys.version_info[:2]==(3,12), 'need 3.12, got '+sys.version" 2>nul
if errorlevel 1 (
    echo [ERROR] The Python found is NOT 3.12.
    "%PY%" --version 2>nul
    echo   torch 2.5.1 requires Python 3.12 exactly.
    echo   Fix options:
    echo     1. Install Python 3.12:  winget install Python.Python.3.12
    echo     2. Or set PY312=C:\path\to\python3.12\python.exe
    pause
    exit /b 1
)
echo [0/6] Using Python: %PY%

REM ---------- create isolated build venv ----------
echo [1/6] Create build venv: %VENV%
if not exist "%VENV%\Scripts\python.exe" (
    "%PY%" -m venv "%VENV%"
    if errorlevel 1 (
        echo [ERROR] Failed to create venv at %VENV%
        pause
        exit /b 1
    )
)
set "PY=%VENV%\Scripts\python.exe"
set "PIP=%VENV%\Scripts\pip.exe"

echo [2/6] Upgrade pip and install PyInstaller
"%PIP%" install -U pip
"%PIP%" install pyinstaller
if errorlevel 1 (
    echo [ERROR] pip / PyInstaller install failed. Check network connection.
    pause
    exit /b 1
)

echo [3/6] Install API layer deps
"%PIP%" install "fastapi>=0.115" "uvicorn[standard]>=0.30" websockets python-multipart "pydantic-settings>=2.4"
if errorlevel 1 (
    echo [ERROR] API deps install failed.
    pause
    exit /b 1
)

echo [4/6] Install CPU torch stack (large download, please wait)
"%PIP%" install torch==2.5.1 torchvision==0.20.1 --extra-index-url https://download.pytorch.org/whl/cpu
if errorlevel 1 (
    echo [ERROR] torch install failed.
    pause
    exit /b 1
)
"%PIP%" install "ultralytics==8.4.114" "opencv-python==4.14.0.94" "numpy==2.5.1" "pillow==12.3.0" "PyYAML==6.0.3" "matplotlib" "dill"
if errorlevel 1 (
    echo [ERROR] inference deps install failed.
    pause
    exit /b 1
)

echo [5/6] Build frontend
pushd "%ROOT%\frontend\web"
call npm run build
if errorlevel 1 (
    popd
    echo [ERROR] Frontend build failed. Run "npm install" in frontend\web first.
    pause
    exit /b 1
)
popd

echo [6/6] PyInstaller
cd /d "%ROOT%"
"%PY%" -m PyInstaller backend\packaging\WasteApp.spec --noconfirm --clean --distpath backend\packaging\dist --workpath backend\packaging\build
if errorlevel 1 (
    echo [ERROR] PyInstaller build failed.
    pause
    exit /b 1
)

REM Note: stop.bat and the user manual are copied to the exe dir by WasteApp.spec (DISTPATH).

echo.
echo ===== BUILD DONE =====
echo Output: backend\packaging\dist\WasteApp\
echo Before shipping, delete the data\ folder inside it.
pause
exit /b 0
