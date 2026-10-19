@echo off
REM AnimationForge AI - one-click launcher (Windows)
cd /d "%~dp0"
where python >nul 2>nul || (echo Python 3.11+ is required: https://www.python.org/downloads/ & pause & exit /b 1)
if not exist .venv (
  echo [setup] Creating virtual environment...
  python -m venv .venv || (pause & exit /b 1)
  call .venv\Scripts\python -m pip install --upgrade pip >nul
  echo [setup] Installing dependencies, first run only...
  call .venv\Scripts\python -m pip install -e . || (pause & exit /b 1)
)
if not exist .env copy .env.example .env >nul
echo.
echo  AnimationForge AI is starting at http://127.0.0.1:8000
echo  (close this window to stop)
echo.
start "" http://127.0.0.1:8000
.venv\Scripts\python -m apps.api.main
pause
