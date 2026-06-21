@echo off
echo.
echo ==========================================
echo   MarkItDown Dashboard - Status
echo ==========================================
echo.
echo Scheduled task:
schtasks /query /tn "MarkItDownDashboard" /fo LIST 2>nul || echo   Not installed.
echo.
echo Running Python processes:
tasklist /fi "imagename eq pythonw.exe" /fo list 2>nul | findstr /i "PID\|python" || echo   None found.
echo.
echo Opening http://localhost:5000 to test...
start "" "http://localhost:5000"
echo.
pause
