@echo off
echo.
echo Removing MarkItDown Dashboard auto-start...
schtasks /delete /tn "MarkItDownDashboard" /f
if %errorlevel% == 0 (
    echo [OK] Auto-start removed.
) else (
    echo [INFO] Task was not installed or already removed.
)
echo.
pause
