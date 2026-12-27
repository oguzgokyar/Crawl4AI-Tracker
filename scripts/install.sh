#!/usr/bin/env bash
# Crawl4AI Tracker v2 - one-shot installer (Linux / macOS)
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR"

if command -v uv >/dev/null 2>&1; then
  echo "▶ uv ile Python paketleri kuruluyor..."
  uv sync
  echo "▶ Playwright Chromium kuruluyor..."
  uv run python -m playwright install chromium
  uv run crawl4ai-setup || true
  if command -v pnpm >/dev/null 2>&1; then
    echo "▶ Frontend (React + Vite) derleniyor..."
    pnpm --dir web install
    pnpm --dir web run build
  fi
  echo "▶ Sağlık kontrolü..."
  uv run crawl4ai-tracker doctor --quick
else
  python3 -m venv .venv
  .venv/bin/pip install --upgrade pip wheel >/dev/null
  .venv/bin/pip install -e .
  .venv/bin/python -m playwright install chromium
  .venv/bin/crawl4ai-tracker doctor --quick
fi

echo "✅ Kurulum tamam. Paneli başlatmak için: ./run.sh"
