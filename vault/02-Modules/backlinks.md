---
id: mod-backlinks
title: Backlink Pilot Modülü
type: module
status: active
scope: backend+frontend
tags:
  - module
  - backlinks
source_files:
  - src/crawl4ai_tracker/modules/backlinks/runner.py
  - src/crawl4ai_tracker/modules/backlinks/service.py
  - src/crawl4ai_tracker/modules/backlinks/router.py
  - src/crawl4ai_tracker/modules/backlinks/schemas.py
  - web/src/features/backlinks/BacklinksPage.tsx
depends_on:
  - "[[data-model]]"
last_verified: 2026-12-27
---

# Backlink Pilot

## Sorumluluk
Domain için tanıtım profili (`backlink_profiles`), opsiyonel harici `BACKLINK_PILOT_DIR` dizin kataloğunun (`targets.yaml`) okunması, başvuru tetikleme, geçmiş takibi ve ekran görüntüsü sunumu.

## Kritik Değişmezler (Invariants)
- `BACKLINK_PILOT_DIR` kurulu değilse sistem çökmez; boş hedef listesi ve açıklayıcı hata mesajı döner.
- Ekran görüntüsü uç noktası (`/api/v1/backlinks/screenshots/{filename}`) path traversal'a karşı `os.path.basename` ile korunur.

## Yüzeyler
- **API:** `/api/v1/backlinks/targets`, `/backlinks/screenshots/{filename}`, `/projects/{domain}/backlinks/{profile,submit,history}`
- **Özel URL:** `/projects/:domain/backlinks`
