---
id: mod-keywords
title: Keyword Pool & Multi-Source Discovery
type: module
status: active
scope: backend+frontend
tags:
  - module
  - keywords
  - discovery
source_files:
  - src/crawl4ai_tracker/modules/keywords/router.py
  - src/crawl4ai_tracker/modules/keywords/service.py
  - src/crawl4ai_tracker/modules/keywords/schemas.py
  - web/src/features/keywords/KeywordsPage.tsx
  - web/src/features/keywords/DiscoveryPage.tsx
  - web/src/features/keywords/DiscoveryTable.tsx
  - web/src/features/keywords/discoveryColumns.tsx
depends_on:
  - "[[credential-vault]]"
  - "[[adapters]]"
last_verified: 2026-12-27
---

# Keyword Pool & Discovery

## Sorumluluk
Proje bazlı aktif ve hariç (excluded) anahtar kelime havuzunu yönetir; GSC, GA4, Google Ads ve CLIProxy LLM site analizinden aday kelime keşfi yapıp havuza toplu ekleme/hariç tutma sağlar.

## Kritik Değişmezler (Invariants)
- Bir anahtar kelime aynı anda hem `active` hem `excluded` olamaz (`save_keyword_pool` çakışan tarafı temizler).
- Keşif adayları `keyword_discoveries` tablosunda `(domain, keyword, source)` benzersizliğiyle önbelleklenir ve API yanıtında anlık `pool_state` (`active | excluded | new`) etiketiyle zenginleştirilir.
- GSC yeniden çekildiğinde önceden hesaplanmış `relevance_score` / `relevance_reason` (1–10 LLM alaka puanı) alanları korunur; tablo her metrik sütununda artan/azalan sıralama ve hızlı `≤3` / `≥7` toplu seçimi destekler.

## Yüzeyler
- **API:** `GET/PUT /api/v1/projects/{domain}/keywords`, `/discoveries`, `/discover/{gsc|ga4|google-ads|llm}`, `/discover/score-relevance`, `/discover/apply`
- **Özel URL:** `/projects/:domain/keywords`, `/projects/:domain/keywords/discover?source=...`
- **Test:** `tests/test_api_v2.py`
