#!/usr/bin/env bash
# One-time setup: Python and Node dependencies, and a .env file.
set -euo pipefail
cd "$(dirname "$0")/.."
command -v uv >/dev/null || { echo "Install uv first: brew install uv"; exit 1; }
command -v npm >/dev/null || { echo "Install Node.js 20+ first: brew install node"; exit 1; }
[ -f .env ] || { cp .env.example .env; echo "Created .env. Add a model key to it for real (non-demo) runs."; }
(cd services/agents && uv sync --extra dev)
(cd apps/web && npm install)
echo "Setup done. Start the app with ./scripts/dev.sh"
