---
id: adr-006
title: Harici AI Ajanları İçin Agent Data API ve MCP Gateway
type: adr
status: accepted
scope: backend
tags:
  - adr
  - mcp
  - api
  - security
source_files:
  - src/crawl4ai_tracker/main.py
  - src/crawl4ai_tracker/cli.py
  - src/crawl4ai_tracker/modules/agent_api/mcp_server.py
  - src/crawl4ai_tracker/modules/agent_api/security.py
last_verified: 2026-12-31
---

# ADR-006: Harici AI Ajanları İçin Agent Data API ve MCP Gateway

## Bağlam
[[ADR-003-pure-seo-scope-no-auth]] kararında v2 geçişi sade tutmak için MCP katmanı geçici olarak kapsam dışı bırakılmıştı. Ancak Crawl4AI Tracker verilerinin (sıralamalar, anlık SERP, GSC/GA4/Ads raporları ve SEO iş akışları) harici AI ajanları ve SEO içerik üretici araçları tarafından doğrudan tüketilmesi gerekti.

## Karar
- Mevcut Web UI'ya kullanıcı login duvarı eklenmeden, yalnızca dış ajan yüzeyine (`/api/v1/agent/*` ve `/mcp`) özel **API Key (`SEO_AGENT_API_KEY` / `SEO_AGENT_READONLY_KEY`) + localhost fail-closed + sliding-window rate limit + SQLite TTL önbellek** katmanı eklendi.
- Resmi `mcp` Python SDK (`FastMCP`, `stateless_http=True`) FastAPI uygulaması içine `/mcp` (Streamable HTTP) olarak gömüldü ve `crawl4ai-tracker mcp` (`stdio`) komutu eklendi.
- Tüm modüller ortak servis katmanından 16 gruplanmış MCP tool + 3 hazır SEO prompt + 2 resource ile sunulur; Vault ham şifreleri asla dışarı açılmaz (**Zero-Secret Proxy**).

## Sonuçlar
- VPS veya özel alan adına taşındığında `SEO_AGENT_API_KEY` tanımlamak yeterlidir; `/mcp` ve `/api/v1/agent/guide` yeni alan adını/IP'yi otomatik tanır.
- `ADR-003`'teki saf SEO Tracker kapsamı ve lokal UI sadeliği korunurken, platform tam dış entegrasyon yeteneği kazandı.
