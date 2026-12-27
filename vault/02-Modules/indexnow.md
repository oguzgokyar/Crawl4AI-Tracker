---
id: mod-indexnow
title: IndexNow Hızlı İndeksleme Modülü
type: module
status: active
scope: backend+frontend
tags:
  - module
  - indexnow
source_files:
  - src/crawl4ai_tracker/modules/indexnow/client.py
  - src/crawl4ai_tracker/modules/indexnow/service.py
  - src/crawl4ai_tracker/modules/indexnow/router.py
  - src/crawl4ai_tracker/modules/indexnow/schemas.py
  - web/src/features/indexnow/IndexNowPage.tsx
depends_on:
  - "[[data-model]]"
last_verified: 2026-12-27
---

# IndexNow

## Sorumluluk
Domain başına 32 karakterlik IndexNow anahtarı üretimi/saklanması, sitede `<key>.txt` canlı doğrulaması, özyinelemeli XML sitemap ayrıştırma (gzip + `sitemapindex` destekli) ve `api.indexnow.org` toplu gönderim geçmişi.

## Kritik Değişmezler (Invariants)
- Sitemap derinliği maksimum 3 seviye, tek gönderim maksimum 10.000 URL ile sınırlandırılmıştır.
- Bloklayıcı `urllib` çağrıları `asyncio.to_thread` ile yürütülür; FastAPI event loop'u bloklanmaz.

## Yüzeyler
- **API:** `/api/v1/projects/{domain}/indexnow/{key,verify,sitemap,submit,history}`
- **Özel URL:** `/projects/:domain/indexnow`
- **Test:** `tests/test_api_v2.py`
