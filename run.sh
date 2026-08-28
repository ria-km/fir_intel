#!/usr/bin/env bash
# FIR Intel demo launcher (macOS/Linux)
set -e
cd "$(dirname "$0")"

if [ ! -d .venv ]; then
  echo "Creating virtual environment..."
  python3 -m venv .venv
fi
source .venv/bin/activate
echo "Installing dependencies..."
pip install -q -r backend/requirements.txt
echo "Starting FIR Intel on http://localhost:8000 ..."
cd backend
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
