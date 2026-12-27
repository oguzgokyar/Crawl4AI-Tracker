# Crawl4AI Tracker v2

Google, Bing, Yandex ve DuckDuckGo için modern, modüler, yüksek performanslı SEO sıralama takip ve SERP analiz platformu.

## Mimari Özeti

- **Backend (`src/crawl4ai_tracker/`):** FastAPI + Pydantic v2 + Async SQLite (WAL / SQLAlchemy 2.0 + Alembic) + WebSocket canlı olay akışı (`/ws/events`) + OpenAPI 3.1 (`/api/docs`).
- **Frontend (`web/`):** React 19 + TypeScript (strict) + Vite 6 + Tailwind CSS v4 + TanStack Query / Table + Recharts + `⌘K` komut paleti + Koyu/Açık tema.
- **Özel URL Rotaları:** Her proje ve sistem ekranı kendi kalıcı, paylaşılabilir linkine sahiptir (`/projects/:domain/overview`, `/rankings`, `/matrix`, `/scan`, `/keywords`, `/keywords/discover`, `/scheduler`, `/indexnow`, `/backlinks`, `/integrations`, `/schedules`, `/settings/vault`, `/settings/api-pool`, `/settings/system`).
- **AI-Native DX & Knowledge Vault:** [AGENTS.md](AGENTS.md) mimari anayasası, Obsidian uyumlu proje hafıza kasası (`vault/` — modül kartları, ADR'ler, playbook'lar, `known-pitfalls.md`, `.base` tabloları ve `architecture.canvas`), OpenAPI → TypeScript kontrat üretimi (`pnpm --dir web run gen:api`) ve 6 aşamalı doğrulama (`scripts/check.ps1`).

## Hızlı Başlangıç

### 1) Lokal / Vitrin Çalıştırma (Önerilen)

```powershell
# Bağımlılıkları kur
uv sync --extra dev
pnpm --dir web install
pnpm --dir web run build

# Paneli başlat (http://127.0.0.1:8080)
uv run python vitrin_run.py
```

### 2) Geliştirme Modu (Backend + Frontend HMR)

```powershell
# Terminal 1: FastAPI backend (:8080)
uv run crawl4ai-tracker serve --reload

# Terminal 2: Vite dev server (:5173 -> /api ve /ws otomatik :8080'e proxylenir)
pnpm --dir web run dev
```

### 3) Docker

```bash
docker compose up -d --build
```

## CLI Komutları

- `uv run crawl4ai-tracker serve --host 127.0.0.1 --port 8080` — Web panelini başlatır.
- `uv run crawl4ai-tracker doctor --quick` — Paket, Playwright Chromium ve SQLite WAL sağlık kontrolü.
- `uv run crawl4ai-tracker migrate-legacy` — Eski `reports/<domain>/*` JSON/TXT dosyalarını SQLite'a aktarır.
- `uv run crawl4ai-tracker export-openapi` — OpenAPI 3.1 şemasını `web/openapi.json` olarak dışa aktarır.

## Doğrulama (Lint + Test + Tip Kontrolü + Build)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\check.ps1
```
