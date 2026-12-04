@echo off
cd /d "%~dp0"

where pythonw >nul 2>&1
if not errorlevel 1 (
    start "" pythonw "%~dp0cfst_gui.pyw"
    exit /b 0
)

where python >nul 2>&1
if not errorlevel 1 (
    python "%~dp0main.py"
    exit /b 0
)

echo Python 3.10+ not found in PATH. Please install Python and check Add to PATH.
pause
