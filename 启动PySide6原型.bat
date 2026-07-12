@echo off
setlocal
cd /d "%~dp0"
python main_qt.py
if errorlevel 1 (
    echo.
    echo Launch failed. Run: python -m pip install -r requirements.txt
    pause
)
