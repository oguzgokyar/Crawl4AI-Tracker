#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
PORT="${1:-8080}"
exec uv run crawl4ai-tracker serve --host 0.0.0.0 --port "$PORT"
