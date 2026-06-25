@echo off
echo.
echo =========================================
echo   Installing MarkItDown Dashboard deps
echo =========================================
echo.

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

echo Installing requirements.txt into .venv...
"%PY%" -m pip install -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Dependency install failed.
    pause
    exit /b 1
)

echo.
echo =========================================
echo   Optional extras (for frame analysis):
echo   pip install scikit-image pytesseract
echo =========================================
echo.
echo All done! Now run: .venv\Scripts\python.exe app.py
echo.
pause
