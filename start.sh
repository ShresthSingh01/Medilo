#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -x ".venv/bin/python" ]; then
  echo "[INFO] Running first-time setup..."
  ./setup.sh
fi

PORT="${PORT:-5055}"
echo "Starting Medilo on http://127.0.0.1:${PORT} ..."
(sleep 2 && (command -v open >/dev/null 2>&1 && open "http://127.0.0.1:${PORT}" || command -v xdg-open >/dev/null 2>&1 && xdg-open "http://127.0.0.1:${PORT}")) >/dev/null 2>&1 &
exec .venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port "${PORT}"
