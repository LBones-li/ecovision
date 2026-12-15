@echo off
setlocal
REM WasteApp exit script: reads data\server.pid and kills the process.
REM This file is shipped inside the dist folder (next to WasteApp.exe).
set "PIDF=%~dp0data\server.pid"
if not exist "%PIDF%" (
    echo WasteApp is not running.
    pause
    exit /b 0
)
for /f "usebackq delims=" %%p in ("%PIDF%") do taskkill /F /PID %%p >nul 2>&1
del "%PIDF%" >nul 2>&1
echo WasteApp stopped.
pause
exit /b 0
