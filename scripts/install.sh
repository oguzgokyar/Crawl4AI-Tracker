#!/usr/bin/env bash
# Crawl4AI Tracker v2 - one-shot installer (Linux / macOS)
# Mevcut uyumlu Playwright Chromium kurulumunu otomatik algılar; ikinci kopya indirmez.
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR"

ensure_browser() {
  local py_cmd="$1"
  local found
  found="$($py_cmd -c "from crawl4ai_tracker.adapters.browser.discovery import find_compatible_browsers_path; print(find_compatible_browsers_path() or '')")"
  if [ -n "$found" ]; then
    echo "▶ Mevcut uyumlu Playwright Chromium bulundu (ikinci kurulum atlandı): $found"
    if [ ! -f .env ] || ! grep -q "^PLAYWRIGHT_BROWSERS_PATH=" .env; then
      echo "PLAYWRIGHT_BROWSERS_PATH=$found" >> .env
      echo "  ↳ .env içine PLAYWRIGHT_BROWSERS_PATH=$found yazıldı."
    fi
  else
    echo "▶ Uyumlu Playwright Chromium bulunamadı, kuruluyor..."
    $py_cmd -m playwright install chromium
  fi
}

if command -v uv >/dev/null 2>&1; then
  echo "▶ uv ile Python paketleri kuruluyor..."
  uv sync
  ensure_browser "uv run python"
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
  ensure_browser ".venv/bin/python"
  .venv/bin/crawl4ai-tracker doctor --quick
fi

echo "✅ Kurulum tamam. Paneli başlatmak için: ./run.sh"
