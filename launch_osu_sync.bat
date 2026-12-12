@echo off
chcp 65001 >nul
cd /d "%~dp0"

where pythonw >nul 2>&1
if %errorlevel%==0 (
    start "" pythonw "osu_map_sync.py"
    exit /b 0
)

where pyw >nul 2>&1
if %errorlevel%==0 (
    start "" pyw "osu_map_sync.py"
    exit /b 0
)

echo [Error] Neither "pythonw" nor "pyw" was found in PATH.
echo Please install Python 3.10+ from https://www.python.org/downloads/
echo and make sure "Add Python to PATH" and "tcl/tk" are enabled.
echo.
pause
exit /b 1
