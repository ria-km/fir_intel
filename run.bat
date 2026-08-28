@echo off
REM FIR Intel demo launcher (Windows)
setlocal
cd /d "%~dp0"

if not exist .venv (
  echo Creating virtual environment...
  python -m venv .venv
  if errorlevel 1 (
    echo Failed to create venv. Make sure Python 3.10+ is installed.
    exit /b 1
  )
)

call .venv\Scripts\activate.bat
echo Installing dependencies (first run only)...
pip install -q -r backend\requirements.txt

echo.
echo Starting FIR Intel on http://localhost:8000 ...
echo.
cd backend
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
