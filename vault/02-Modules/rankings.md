---
id: mod-rankings
title: Rankings, Matrix & Export Modülü
type: module
status: active
scope: backend+frontend
tags:
  - module
  - rankings
source_files:
  - src/crawl4ai_tracker/modules/rankings/router.py
  - src/crawl4ai_tracker/modules/rankings/service.py
  - src/crawl4ai_tracker/modules/rankings/matrix_ads.py
  - src/crawl4ai_tracker/modules/rankings/schemas.py
  - web/src/features/rankings/RankingsPage.tsx
  - web/src/features/rankings/KeywordDetailSheet.tsx
  - web/src/features/matrix/MatrixPage.tsx
  - web/src/shared/components/LiveScanBanner.tsx
depends_on:
  - "[[data-model]]"
  - "[[projects]]"
last_verified: 2026-12-27
---

# Rankings, Matrix & Export

## Sorumluluk
Son sıralama sorguları, 7 noktalı sparkline, kelime detay geçmişi + rakipler, çoklu motor × cihaz matrisi, tarama koşu geçmişi ve CSV/Markdown dışa aktarımı.

## Kritik Değişmezler (Invariants)
- Tüm sorgular doğrudan indeksli SQLite tablolarından (`scan_runs`, `rankings`) yapılır; diskten geçmiş JSON okunmaz.
- `RankingsPage` tüm filtreleri (`engine`, `vertical`, `device`, `q`, `filter`, `keyword`) URL query parametrelerinde tutar; F5 yenilemede state kaybolmaz.
- CSV export UTF-8 BOM (`\ufeff`) ile döner (Excel Türkçe karakter uyumluluğu).
- Motor Matrisi (`GET /matrix`) her arama motoru için tek sütun (`google`, `bing`, `yandex`, `duckduckgo`) döner ve desktop/mobil arasında cihaz belirteci göstermeden en iyi (en düşük sayısal) sırayı seçer; ayrıca her anahtar kelimeye `keyword_ads_metrics` tablosundan Google Ads metriklerini (`search_volume`, `competition`, `cpc_low`, `cpc_high`, `fetched_at`) ekler ve `POST /matrix/refresh-ads` tüm aktif kelimeleri `generateKeywordHistoricalMetrics` ile canlı tazeler.

## Yüzeyler
- **API:** `/api/v1/projects/{domain}/rankings`, `/rankings/keyword`, `/matrix`, `/matrix/refresh-ads`, `/runs`, `/export/csv`, `/export/md`
- **Özel URL:** `/projects/:domain/rankings`, `/projects/:domain/matrix`
- **Test:** `tests/test_api_v2.py`
