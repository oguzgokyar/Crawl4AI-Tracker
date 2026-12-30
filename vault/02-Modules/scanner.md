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
- Farklı arama motorları (`google`, `bing`, `yandex`, `duckduckgo`) paralel çalışır; aynı motor içindeki cihazlar sıralı kalır. Bing/DuckDuckGo/Yandex kelime bazında kontrollü eşzamanlılık (`ENGINE_CONCURRENCY`) kullanır.
- Google taramalarında aktif ve kotası müsait **Serper.dev** anahtarı (Web/Görsel/Video/Alışveriş) veya `SERPER_API_KEY` env varsa tarayıcı açılmadan önce öncelikli olarak `SERPER_CONCURRENCY=5` ile paralel çalıştırılır. Önceki sırası 1–10 olan kelimelerde `num=10` (1 kredi) ve erken çıkış, 11+ veya sırasız kelimelerde tek çağrıda `num=30` (2 kredi) uygulanır; aynı taramada Masaüstü + Mobil seçiliyse Serper.dev yanıtları tarama içi önbellekle (`serper_cache`) tekilleştirilir.
- Manuel tarama başlatıldığında arka plan zamanlayıcı taraması çalışıyorsa kullanıcıya öncelik verilir.
- Google CAPTCHA tespit edildiğinde yalnızca kalan `(engine, device, keywords)` kuyruğu `_paused_context["jobs"]` içinde saklanır; kullanıcı doğrulama penceresini kapattıktan sonra `/scanner/captcha/resolve` ile tam kaldığı yerden devam eder (`build_google_browser_spec` tüm tarayıcı/kontrol/doğrulama süreçlerinde aynı profil/UA/dil ayarını paylaşır).

## Yüzeyler
- **API:** `/api/v1/scanner/status`, `/start`, `/stop`, `/clear`, `/captcha/status`, `/captcha/launch`, `/captcha/resolve`
- **WebSocket:** `/ws/events` (`scan.snapshot`, `scan.started`, `scan.phase`, `scan.active`, `scan.progress`, `scan.captcha_paused`, `scan.completed`) — `active_targets` o an taranan `(keyword, engine, device)` listesini taşır ve her kelime bittiği saniye SQLite'a anlık kaydedilir.
- **Özel URL:** `/projects/:domain/scan` + her sayfada üst bardan açılan `LiveScanDrawer`
- **Test:** `tests/test_scanner_and_edge_cases.py`
