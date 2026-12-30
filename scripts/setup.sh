#!/usr/bin/env bash
# setup.sh — First-time setup on macOS/Linux. Run: bash scripts/setup.sh
# Requires Python 3.11+ and Node.js 20+.
set -euo pipefail
cd "$(dirname "$0")/.."

[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r backend/requirements.txt

(cd frontend && npm install)

if [ ! -f backend/data/nfl.duckdb ]; then
  echo "Building the database from nflverse (several minutes)..."
  (cd backend && ../.venv/bin/python data/fetch.py)
fi

echo
echo "Setup complete. Start the app in two terminals:"
echo "  cd backend && ../.venv/bin/python -m uvicorn main:app --reload --port 8000"
echo "  cd frontend && npm run dev"
