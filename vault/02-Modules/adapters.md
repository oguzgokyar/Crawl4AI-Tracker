---
id: mod-adapters
title: Search Engines, Browser & Discovery Adapters
type: module
status: active
scope: backend
tags:
  - module
  - adapters
  - plugins
source_files:
  - src/crawl4ai_tracker/adapters/engines/base.py
  - src/crawl4ai_tracker/adapters/engines/google.py
  - src/crawl4ai_tracker/adapters/engines/bing.py
  - src/crawl4ai_tracker/adapters/engines/yandex.py
  - src/crawl4ai_tracker/adapters/engines/duckduckgo.py
  - src/crawl4ai_tracker/adapters/browser/discovery.py
  - src/crawl4ai_tracker/adapters/browser/runtime.py
  - src/crawl4ai_tracker/adapters/browser/google_session.py
  - src/crawl4ai_tracker/adapters/browser/serper_api.py
  - src/crawl4ai_tracker/adapters/connectors/google_auth.py
  - src/crawl4ai_tracker/adapters/connectors/gsc.py
  - src/crawl4ai_tracker/adapters/connectors/ga4.py
  - src/crawl4ai_tracker/adapters/connectors/google_ads.py
  - src/crawl4ai_tracker/adapters/connectors/llm_client.py
  - src/crawl4ai_tracker/adapters/connectors/llm_relevance.py
depends_on:
  - "[[system-overview]]"
last_verified: 2026-12-27
---

# Adapters Katmanı

## Sorumluluk
Dış sistemlere (arama motorları, Playwright/CDP tarayıcıları, Google API'leri ve CLIProxy LLM) erişimi izole ve değiştirilebilir kılar.

## Kritik Değişmezler (Invariants)
- **Arama Motorları:** Her motor `BaseEngine`'den türer, `@register_engine("<id>")` ile kaydolur ve `adapters/engines/__init__.py` içinde import edilir.
- **Domain Eşleştirme:** `BaseEngine.domains_match` yalnızca tam domain veya alt-domain (`blog.betonax.com` ↔ `betonax.com`) eşleştirir; yanlış pozitif ek eşleştirmesi (`ax.com`) yapmaz.
- **Google URL Kuralı:** Tek alan adı (`www.google.com`) + `gl/hl` + `&start=` sayfalama kullanılır; `&num=` parametresi bot sinyali ürettiği için yasaktır.
- **Connector Bağımlılık Enjeksiyonu:** `gsc`, `ga4`, `google_ads`, `llm_client`, `llm_relevance` doğrudan DB import etmez; `load_secret` ve `mark_verified` async callback'leri alır.
- **Google Ads API Sürümü:** `google_ads.py` `v23` kullanır ve HTML 404/502 yanıtlarına karşı `_safe_json` ile korunur.

## İlgili Reçeteler
- [[add-search-engine]] · [[add-discovery-connector]] · [[known-pitfalls]]
