#!/usr/bin/env bash
# Start the dashboard: ./run.sh [port]   (default 8080)
set -euo pipefail
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="${SEO_PYTHON:-$PROJECT_DIR/.venv/bin/python}"
[[ -x "$PY" ]] || PY="python3"
cd "$(dirname "$PROJECT_DIR")"
exec "$PY" -m seo_rank_tracker.dashboard "${1:-${PORT:-8080}}"
