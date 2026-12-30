---
id: mod-system
title: System Meta, Doctor & Migration Modülü
type: module
status: active
scope: backend+frontend
tags:
  - module
  - system
  - diagnostics
source_files:
  - src/crawl4ai_tracker/modules/system/router.py
  - src/crawl4ai_tracker/modules/system/service.py
  - src/crawl4ai_tracker/modules/system/browser_settings.py
  - src/crawl4ai_tracker/modules/system/backup.py
  - src/crawl4ai_tracker/modules/system/updater.py
  - src/crawl4ai_tracker/modules/system/schemas.py
  - src/crawl4ai_tracker/core/supervisor.py
  - src/crawl4ai_tracker/cli.py
  - web/src/features/settings/SystemHealthPage.tsx
  - web/src/features/settings/BrowserSettingsCard.tsx
  - web/src/features/settings/UpdateCard.tsx
  - web/src/features/settings/BackupCard.tsx
depends_on:
  - "[[adapters]]"
  - "[[data-model]]"
last_verified: 2026-12-27
---

# System Meta & Doctor

## Sorumluluk
Kayıtlı arama motorları/cihaz/konum meta verilerini (`/system/meta`), paket + Playwright Chromium + SQLite WAL sağlık kontrollerini (`/system/health`), isteğe bağlı eski rapor içe aktarımını (`/system/migrate-legacy`) ve konteyner yeniden başlatmadan düşük CPU ile GitHub Release ön-derlenmiş paket self-update akışını (`/system/update/*` + `core/supervisor.py`) sunar.

## Kritik Değişmezler (Invariants)
- `GET /api/v1/system/meta` motor listesini `@register_engine` kayıt defterinden dinamik okur; yeni motor eklendiğinde elle güncelleme gerekmez.
- CLI `crawl4ai-tracker doctor --quick` Docker `HEALTHCHECK` komutu olarak kullanılır; çıkış kodu `0` sağlıklı, `1` eksik demektir.

## Yüzeyler
- **API:** `GET /api/v1/system/meta`, `GET /api/v1/system/health`, `GET/PUT /api/v1/system/browser`, `POST /api/v1/system/browser/test`, `POST /api/v1/system/migrate-legacy`, `GET /api/v1/system/backup/export`, `POST /api/v1/system/backup/import`, `GET /api/v1/system/update/check`, `GET /api/v1/system/update/status`, `POST /api/v1/system/update/apply`, `POST /api/v1/system/update/rollback`
- **CLI:** `crawl4ai-tracker serve | supervise | doctor | migrate-legacy | export-openapi | mcp`
- **Özel URL:** `/settings/system`
- **Test:** `tests/test_api_v2.py`, `tests/test_system_updater.py`, `tests/test_browser_settings.py`
