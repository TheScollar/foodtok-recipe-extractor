@echo off
cd /d "%~dp0"

where ffmpeg >nul 2>nul
if errorlevel 1 (
    echo WARNING: ffmpeg was not found on PATH. Video downloads will fail.
    echo If you just installed ffmpeg, close this window and open a new terminal.
    echo.
)

if not exist ".venv\Scripts\activate.bat" (
    echo ERROR: .venv not found. Run this first:
    echo   python -m venv .venv
    echo   .venv\Scripts\activate
    echo   pip install -r requirements.txt
    pause
    exit /b 1
)

call .venv\Scripts\activate.bat

python -m app.first_run_setup

echo Starting FoodTok Recipe Extractor backend on http://127.0.0.1:5000
echo Press Ctrl+C to stop, or just close this window.
echo.

uvicorn app.main:app --host 127.0.0.1 --port 5000

pause
