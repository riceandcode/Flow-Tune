@echo off
cd /d "%~dp0"

:: First time setup: auto-create venv & install dependencies if missing
if not exist ".\.venv\Scripts\python.exe" (
    echo [1/2] Setting up virtual environment...
    python -m venv .venv
    echo [2/2] Installing dependencies...
    ".\.venv\Scripts\pip.exe" install -r requirements.txt
)

echo Starting YouTube Music Desktop Player in Debug Mode...
".\.venv\Scripts\python.exe" main.py
pause
