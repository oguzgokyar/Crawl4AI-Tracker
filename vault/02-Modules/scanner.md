---
id: mod-scanner
title: Live Scanner & CAPTCHA Orchestrator
type: module
status: active
scope: backend+frontend
tags:
  - module
  - scanner
  - websocket
source_files:
  - src/crawl4ai_tracker/modules/scanner/orchestrator.py
  - src/crawl4ai_tracker/modules/scanner/engine_runner.py
  - src/crawl4ai_tracker/modules/scanner/router.py
  - src/crawl4ai_tracker/modules/scanner/schemas.py
  - web/src/features/scanner/ScannerPage.tsx
  - web/src/app/layout/LiveScanDrawer.tsx
depends_on:
  - "[[rankings]]"
  - "[[credential-vault]]"
  - "[[adapters]]"
last_verified: 2026-12-27
---

# Live Scanner & CAPTCHA Orchestrator

## Sorumluluk
Durum makinesi (`idle → queued → running → paused_captcha | stopping`) ile Crawl4AI/Playwright taramalarını yönetir, Google API Havuzu öncelikli fallback sağlar ve `/ws/events` üzerinden canlı ilerleme yayınlar.

## Kritik Değişmezler (Invariants)
- `ScanOrchestrator` yalnızca `app.state.scanner` üzerinden enjekte edilir; global değişken kullanılmaz.
- Google Web taramalarında aktif ve kotası müsait Custom Search API anahtarı varsa tarayıcı açılmadan önce API havuzu denenir.
- Manuel tarama başlatıldığında arka plan zamanlayıcı taraması çalışıyorsa kullanıcıya öncelik verilir.
- Google CAPTCHA tespit edildiğinde kalan kelimeler `_paused_context` içinde saklanır; kullanıcı doğrulama sonrası `/scanner/captcha/resolve` ile kaldığı yerden devam eder.

## Yüzeyler
- **API:** `/api/v1/scanner/status`, `/start`, `/stop`, `/clear`, `/captcha/status`, `/captcha/launch`, `/captcha/resolve`
- **WebSocket:** `/ws/events` (`scan.snapshot`, `scan.started`, `scan.phase`, `scan.progress`, `scan.captcha_paused`, `scan.completed`)
- **Özel URL:** `/projects/:domain/scan` + her sayfada üst bardan açılan `LiveScanDrawer`
- **Test:** `tests/test_scanner_and_edge_cases.py`
