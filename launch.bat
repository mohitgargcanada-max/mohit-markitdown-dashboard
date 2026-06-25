@echo off
echo.
echo ==========================================
echo   MarkItDown Dashboard - Launcher
echo ==========================================
echo.

:: Prefer the repo-local virtual environment.
if not exist ".venv\Scripts\python.exe" (
    echo Creating local Python 3.12 virtual environment...
    py -3.12 -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Python 3.12 not found. Install Python 3.12 or run: py -0p
        pause
        exit /b 1
    )
)

set "PY=.venv\Scripts\python.exe"

:: Check Python
"%PY%" --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Local Python environment is not working.
    pause
    exit /b 1
)

:: Install dependencies if needed
echo Checking dependencies...
"%PY%" -m pip show flask >nul 2>&1
if errorlevel 1 (
    echo Installing dependencies from requirements.txt...
    "%PY%" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [ERROR] Dependency install failed.
        pause
        exit /b 1
    )
)

"%PY%" -m pip show markitdown >nul 2>&1
if errorlevel 1 (
    echo Installing dependencies from requirements.txt...
    "%PY%" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [ERROR] Dependency install failed.
        pause
        exit /b 1
    )
)

echo.
echo Starting MarkItDown Dashboard...
echo Open your browser at: http://localhost:5000
echo Press CTRL+C to stop.
echo.

:: Launch Flask and open browser
start "" "http://localhost:5000"
"%PY%" app.py

pause
