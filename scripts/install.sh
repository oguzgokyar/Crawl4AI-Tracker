#!/usr/bin/env bash
# Crawl4AI Tracker - one-shot installer (Linux / macOS).
#
#   git clone https://github.com/oguzgokyar/Crawl4AI-Tracker.git seo_rank_tracker
#   cd seo_rank_tracker && ./scripts/install.sh
#
# Installs: Python venv, requirements (Crawl4AI + Playwright), Playwright's
# Chromium build, Crawl4AI post-install setup, then runs the health check.
#
# Options:
#   --no-deps   skip Chromium's OS libraries (no sudo / already installed)
#   --python X  python interpreter to use (default: python3)
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PARENT_DIR="$(dirname "$PROJECT_DIR")"
PYTHON_BIN="python3"
WITH_DEPS=1

while [[ $# -gt 0 ]]; do
  case "$1" in
    --no-deps) WITH_DEPS=0; shift ;;
    --python) PYTHON_BIN="$2"; shift 2 ;;
    *) echo "Bilinmeyen seçenek: $1" >&2; exit 2 ;;
  esac
done

if [[ "$(basename "$PROJECT_DIR")" != "seo_rank_tracker" ]]; then
  echo "❌ Klasör adı 'seo_rank_tracker' olmalı (Python paket adı)." >&2
  echo "   git clone https://github.com/oguzgokyar/Crawl4AI-Tracker.git seo_rank_tracker" >&2
  exit 1
fi

"$PYTHON_BIN" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' \
  || { echo "❌ Python 3.10+ gerekli." >&2; exit 1; }

VENV="$PROJECT_DIR/.venv"
if [[ ! -x "$VENV/bin/python" ]]; then
  echo "▶ Sanal ortam oluşturuluyor: $VENV"
  "$PYTHON_BIN" -m venv "$VENV"
fi
PY="$VENV/bin/python"

echo "▶ Python paketleri (Crawl4AI, Playwright, ...)"
"$PY" -m pip install --upgrade pip wheel >/dev/null
"$PY" -m pip install -r "$PROJECT_DIR/requirements.txt"

echo "▶ Playwright Chromium kuruluyor"
if [[ "$WITH_DEPS" == "1" && "$(uname -s)" == "Linux" ]]; then
  if [[ "$(id -u)" == "0" ]]; then
    "$PY" -m playwright install --with-deps chromium
  elif command -v sudo >/dev/null 2>&1; then
    "$PY" -m playwright install chromium
    sudo "$PY" -m playwright install-deps chromium
  else
    echo "⚠️  root/sudo yok: sistem kütüphaneleri atlandı (gerekirse: playwright install-deps chromium)"
    "$PY" -m playwright install chromium
  fi
else
  "$PY" -m playwright install chromium
fi

echo "▶ Crawl4AI kurulum sonrası ayarlar"
"$VENV/bin/crawl4ai-setup" || echo "⚠️  crawl4ai-setup uyarı verdi; aşağıdaki doctor sonucu belirleyicidir."

echo "▶ Sağlık kontrolü"
cd "$PARENT_DIR"
"$PY" -m seo_rank_tracker.doctor

cat <<EOF

✅ Kurulum tamam. Paneli başlatmak için:
   $PROJECT_DIR/run.sh            # http://localhost:8080
EOF
