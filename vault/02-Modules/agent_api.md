---
id: mod-agent-api
title: Agent Data API & MCP Gateway
type: module
status: active
scope: backend+frontend
tags:
  - module
  - mcp
  - agent-api
  - security
source_files:
  - src/crawl4ai_tracker/modules/agent_api/router.py
  - src/crawl4ai_tracker/modules/agent_api/settings_router.py
  - src/crawl4ai_tracker/modules/agent_api/settings_service.py
  - src/crawl4ai_tracker/modules/agent_api/mcp_server.py
  - src/crawl4ai_tracker/modules/agent_api/mcp_prompts.py
  - src/crawl4ai_tracker/modules/agent_api/security.py
  - src/crawl4ai_tracker/modules/agent_api/cache.py
  - src/crawl4ai_tracker/modules/agent_api/serp_service.py
  - src/crawl4ai_tracker/modules/agent_api/analytics_service.py
  - src/crawl4ai_tracker/modules/agent_api/gateway_service.py
  - src/crawl4ai_tracker/modules/agent_api/schemas.py
  - web/src/features/settings/AgentApiPage.tsx
  - web/src/features/settings/AgentConfigSnippets.tsx
depends_on:
  - "[[projects]]"
  - "[[rankings]]"
  - "[[credential-vault]]"
  - "[[adapters]]"
last_verified: 2026-12-31
---

# Agent Data API & MCP Gateway

## Sorumluluk
Crawl4AI Tracker'ın tüm yeteneklerini (marka sıralama/değişim, anlık Google SERP + PAA/ilgili aramalar, tek çağrılık SEO içerik brifi, GSC/GA4/Google Ads raporları, kelime havuzu/keşif, canlı tarama, zamanlayıcı, IndexNow, Backlink Pilot ve sistem sağlığı) harici AI ajanlarına ve SEO içerik üretici araçlarına **çift protokol (REST `/api/v1/agent/*` + MCP `/mcp` HTTP / `stdio`)** ile sunar.

## Kritik Değişmezler (Invariants)
- **Zero-Secret Proxy:** Hiçbir Vault kaydı, OAuth token, `refresh_token`, `developer_token` veya Serper anahtarı dış yanıt/MCP çıktısına sızmaz; istemci yalnızca `domain` gönderir.
- **Fail-Closed Güvenlik:** `SEO_AGENT_API_KEY` veya `SEO_AGENT_READONLY_KEY` tanımlıysa `Authorization: Bearer` / `X-API-Key` zorunludur. Tanımlı değilse yalnızca `localhost` (`127.0.0.1` / `::1`) erişebilir; dış IP'ler `403` alır.
- **Okuma/Yazma Ayrımı:** `SEO_AGENT_READONLY_KEY` ile yalnızca okuma/sorgu araçları çalışır; yazma aksiyonları hem REST'te (`403`) hem MCP'de (`PermissionError`) reddedilir.
- **VPS / Alan Adı Taşınabilirliği:** `FastMCP` varsayılan olarak `enable_dns_rebinding_protection=False` (opsiyonel `SEO_AGENT_ALLOWED_HOSTS` ile sınırlandırılabilir) ve `stateless_http=True` çalışır; `/api/v1/agent/guide` gelen `X-Forwarded-Proto` / `Host` başlığından dinamik URL üretir.
- **Maliyet Koruması:** SQLite `external_query_cache` (SERP 4 sa, GSC/GA4 30 dk, Ads hacim 7 gün TTL) + bellek-içi `SlidingWindowLimiter`.

## Yüzeyler
- **REST:** `/api/v1/agent/guide`, `/projects`, `/brands/{domain}/summary`, `/serp/query`, `/serp/keyword-metrics`, `/content-brief`, `/integrations/{domain}/{gsc|ga4|google-ads}`, `/scanner`, `/schedules`, `/brands/{domain}/indexnow`, `/backlinks`, `/system`
- **Yönetim API:** `/api/v1/settings/agent-api`, `/keys/rotate`, `/keys/{scope}`, `/cache/clear`, `/test`
- **Özel URL:** `/settings/agent-api`
- **MCP:** `POST/GET /mcp` (Streamable HTTP) ve `crawl4ai-tracker mcp` (`stdio`) — 16 tool, 3 prompt, 2 resource.
- **Test:** `tests/test_agent_api_and_mcp.py`
- **Karar:** [[ADR-006-agent-api-and-mcp-gateway]]
