@echo off
rem FreeGlyph launcher: sets up a private Python environment on first run, then starts the app.
setlocal
set "HERE=%~dp0"
set "VENV=%LOCALAPPDATA%\FreeGlyph\venv"
if not exist "%VENV%\Scripts\python.exe" (
    echo Setting up FreeGlyph for the first time - this takes a minute...
    where py >nul 2>nul && (py -3 -m venv "%VENV%") || (python -m venv "%VENV%")
    if errorlevel 1 goto :nopython
)
"%VENV%\Scripts\python.exe" -c "import PySide6, shapely, fontTools" >nul 2>nul
if errorlevel 1 (
    echo Installing dependencies...
    "%VENV%\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r "%HERE%requirements.txt"
    if errorlevel 1 ( echo Dependency install failed. & pause & exit /b 1 )
)
start "" "%VENV%\Scripts\pythonw.exe" "%HERE%main.py"
exit /b 0
:nopython
echo Python 3.10+ is required. Install it from python.org and run this again.
pause
exit /b 1
