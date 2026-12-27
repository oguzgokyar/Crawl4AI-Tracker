---
id: arch-system-overview
title: Sistem Mimarisi ve Çalışma Modları
type: architecture
status: active
scope: backend+frontend
tags:
  - architecture
  - runtime
source_files:
  - src/crawl4ai_tracker/main.py
  - src/crawl4ai_tracker/cli.py
  - src/crawl4ai_tracker/adapters/browser/runtime.py
  - vitrin_run.py
  - Dockerfile
depends_on:
  - "[[data-model]]"
  - "[[route-map]]"
  - "[[adapters]]"
last_verified: 2026-12-27
---

# Sistem Mimarisi ve Çalışma Modları

Crawl4AI Tracker v2, tek süreç ve tek port (`:8080`) üzerinden çalışan **Modüler Monolit (FastAPI) + SPA (React 19 + TypeScript)** yapısındadır.

## Katmanlar

1. **HTTP / WS Girişi (`src/crawl4ai_tracker/main.py`):**
   - `/api/v1/*`: 9 dikey modülün OpenAPI 3.1 uyumlu REST uç noktaları.
   - `/ws/events`: `EventBus` üzerinden canlı tarama ilerlemesi, faz değişimi ve CAPTCHA bildirimleri.
   - `/{full_path:path}`: Derlenmiş `web/dist` varlıkları + özel URL'ler için SPA history fallback.
2. **Paylaşılan Durum (`app.state`):**
   - `app.state.db` (`DatabaseManager`), `app.state.events` (`EventBus`), `app.state.scanner` (`ScanOrchestrator`).
   - Modül seviyesinde global mutable state yasaktır.
3. **Dikey Modüller (`modules/*`):** Her modül kendi `schemas.py`, `service.py`, `router.py` katmanını izole tutar.
4. **Adaptörler (`adapters/*`):** Arama motorları (`@register_engine`), tarayıcı çalışma zamanı ve keşif bağlayıcıları.

## Tarayıcı Çalışma Modları (`SEO_BROWSER_MODE`)

| Mod | Tetikleyici | Davranış |
|---|---|---|
| `embedded` (varsayılan) | Lokal Windows/macOS/Docker | Crawl4AI kendi Playwright Chromium örneğini persistent profille (`data/chrome_profile_seo`) başlatır. |
| `server` | `SEO_SHARED_SCRIPTS_DIR/browser_lifecycle.py` varsa | Ortak CDP (`:9223`) tarayıcısını ve opsiyonel `SEO_NOVNC_URL` bağlantısını kullanır. |

> [!tip] Görsel Harita
> Katman bağlantılarını görsel olarak incelemek için [[architecture.canvas]] dosyasını açın.
