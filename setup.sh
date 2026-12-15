#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

echo "=== Medilo Fast Setup (macOS / Linux) ==="

if [ ! -x ".venv/bin/python" ]; then
  echo "[1/3] Creating Python virtual environment (.venv)..."
  if command -v uv >/dev/null 2>&1; then
    uv venv .venv
  else
    python3 -m venv .venv
  fi
fi

echo "[2/3] Installing Python dependencies..."
if command -v uv >/dev/null 2>&1; then
  uv pip install --python .venv/bin/python -r requirements.txt
else
  .venv/bin/python -m pip install -r requirements.txt
fi

if [ ! -f ".env" ] && [ -f ".env.example" ]; then
  cp .env.example .env
  echo "[INFO] Created .env from .env.example (add your GEMINI_API_KEY / MURF_API_KEY if using cloud mode)."
fi

if [ ! -f "frontend/dist/index.html" ]; then
  if command -v npm >/dev/null 2>&1; then
    echo "[3/3] Building React frontend..."
    (cd frontend && npm install && npm run build)
  else
    echo "[WARN] Node/npm not found and frontend/dist/index.html is missing."
  fi
else
  echo "[3/3] Pre-built frontend/dist found (skipping Node build)."
fi

chmod +x start.sh setup.sh 2>/dev/null || true
echo "Setup complete! Run ./start.sh to launch Medilo."
