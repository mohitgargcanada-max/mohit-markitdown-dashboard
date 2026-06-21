@echo off
setlocal enabledelayedexpansion

echo.
echo ==========================================
echo   MarkItDown Dashboard - Service Install
echo ==========================================
echo.
echo This will configure the dashboard to start
echo automatically when you log into Windows.
echo.

:: Get the directory where this bat file lives
set "APP_DIR=%~dp0"
set "APP_DIR=%APP_DIR:~0,-1%"
set "APP_PY=%APP_DIR%\app.py"
set "TASK_NAME=MarkItDownDashboard"

:: Find pythonw.exe (silent python — no terminal window)
for /f "tokens=*" %%i in ('where pythonw 2^>nul') do set "PYTHONW=%%i"
if not defined PYTHONW (
    for /f "tokens=*" %%i in ('where python 2^>nul') do set "PYTHON=%%i"
    if defined PYTHON (
        set "PYTHONW=!PYTHON:python.exe=pythonw.exe!"
    )
)
if not defined PYTHONW (
    echo [ERROR] Could not find pythonw.exe
    echo Make sure Python is installed and on PATH.
    pause & exit /b 1
)

echo Found Python: %PYTHONW%
echo App directory: %APP_DIR%
echo.

:: Create the scheduled task
:: Trigger: on logon of current user
:: Action: run pythonw.exe app.py silently
:: Start in: app directory (important for .env loading)

schtasks /delete /tn "%TASK_NAME%" /f >nul 2>&1

schtasks /create ^
  /tn "%TASK_NAME%" ^
  /tr "\"%PYTHONW%\" \"%APP_PY%\"" ^
  /sc ONLOGON ^
  /rl HIGHEST ^
  /f

if %errorlevel% == 0 (
    echo.
    echo [OK] Service installed successfully!
    echo.
    echo The dashboard will now start automatically
    echo every time you log into Windows.
    echo.
    echo Access it at: http://localhost:5000
    echo.
    echo To start it right now without rebooting:
    echo   schtasks /run /tn "%TASK_NAME%"
    echo.
    echo To uninstall auto-start:
    echo   Run service_uninstall.bat
    echo.
    
    :: Offer to start now
    choice /c YN /m "Start the dashboard right now?"
    if !errorlevel! == 1 (
        echo Starting dashboard...
        schtasks /run /tn "%TASK_NAME%"
        timeout /t 3 /nobreak >nul
        start "" "http://localhost:5000"
        echo Dashboard started. Opening browser...
    )
) else (
    echo.
    echo [ERROR] Failed to create scheduled task.
    echo Try running this file as Administrator.
    echo Right-click service_install.bat ^> Run as administrator
)

echo.
pause
