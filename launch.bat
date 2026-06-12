@echo off
echo.
echo ==========================================
echo   MarkItDown Dashboard - Launcher
echo ==========================================
echo.

:: Check Python
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found. Please install from https://python.org
    pause
    exit /b 1
)

:: Install dependencies if needed
echo Checking dependencies...
pip show flask >nul 2>&1
if errorlevel 1 (
    echo Installing Flask...
    pip install flask
)

pip show markitdown >nul 2>&1
if errorlevel 1 (
    echo Installing MarkItDown (all formats)...
    pip install "markitdown[all]"
)

echo.
echo Starting MarkItDown Dashboard...
echo Open your browser at: http://localhost:5000
echo Press CTRL+C to stop.
echo.

:: Launch Flask and open browser
start "" "http://localhost:5000"
python app.py

pause
