#!/usr/bin/env bash
# Start the dashboard: ./run.sh [port]   (default 8080)
set -euo pipefail
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="${SEO_PYTHON:-$PROJECT_DIR/.venv/bin/python}"
[[ -x "$PY" ]] || PY="python3"
exec "$PY" "$PROJECT_DIR/dashboard.py" "${1:-${PORT:-8080}}"
