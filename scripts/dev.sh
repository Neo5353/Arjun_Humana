#!/usr/bin/env bash
# Starts the backend (http://localhost:8000) and the web app (http://localhost:3000).
set -euo pipefail
cd "$(dirname "$0")/.."
trap 'kill 0' EXIT INT TERM
(cd services/agents && uv run uvicorn app.main:app --reload --port 8000) &
(cd apps/web && npm run dev) &
sleep 3
echo
echo "Arjun_Humana is starting: open http://localhost:3000"
wait
