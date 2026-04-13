#!/usr/bin/env bash
# Smoke test: HTTP health (full MCP session needs client handshake).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"
if [[ -x .venv/bin/python ]]; then
  PY=.venv/bin/python
else
  PY=python3
fi

PORT="${PORT:-8766}"
export PORT
BASE="http://127.0.0.1:${PORT}"

$PY -m meal_diary_mcp.server &
PID=$!
cleanup() { kill "$PID" 2>/dev/null || true; }
trap cleanup EXIT

for _ in $(seq 1 40); do
  if curl -fsS "$BASE/health" >/dev/null 2>&1; then
    break
  fi
  sleep 0.25
done

curl -fsS "$BASE/health" | grep -q healthy
echo "OK: health endpoint"
