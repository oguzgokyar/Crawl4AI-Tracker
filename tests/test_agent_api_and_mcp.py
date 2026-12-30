"""End-to-end tests for the External Agent Data API (/api/v1/agent/*) and MCP Gateway (/mcp)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient

from crawl4ai_tracker.adapters.connectors.base import DiscoveredKeyword
from crawl4ai_tracker.adapters.engines.base import KeywordRankResult, SearchResultItem, SerpFeatures
from crawl4ai_tracker.core.config import Settings
from crawl4ai_tracker.main import create_app
from crawl4ai_tracker.modules.agent_api import analytics_service, serp_service
from crawl4ai_tracker.modules.rankings import service as rankings_service
from crawl4ai_tracker.modules.vault import service as vault_service
from crawl4ai_tracker.modules.vault.schemas import (
    DomainIntegrationUpdate,
    GoogleApiKeyCreate,
    VaultSecretCreate,
)


def _make_app(tmp_path: Path, **settings_kwargs: Any):
    tmp_path.mkdir(parents=True, exist_ok=True)
    db_file = tmp_path / "agent_test.db"
    cfg = Settings(
        db_path=db_file,
        enable_scheduler=False,
        **settings_kwargs,
    )
    return create_app(
        settings=cfg,
        database_url=f"sqlite+aiosqlite:///{db_file.as_posix()}",
        enable_scheduler=False,
    )


async def test_auth_fail_closed_and_scopes(tmp_path: Path) -> None:
    # 1. No API keys configured: localhost allowed, remote X-Forwarded-For rejected with 403
    app_local = _make_app(tmp_path / "local")
    async with (
        app_local.router.lifespan_context(app_local),
        AsyncClient(transport=ASGITransport(app=app_local), base_url="http://127.0.0.1:8080") as client,
    ):
        r_ok = await client.get("/api/v1/agent/projects")
        assert r_ok.status_code == 200

        r_remote = await client.get(
            "/api/v1/agent/projects", headers={"X-Forwarded-For": "203.0.113.55"}
        )
        assert r_remote.status_code == 403

    # 2. With API keys configured: missing/wrong -> 401, readonly -> read 200 / write 403, write -> 201
    app_auth = _make_app(
        tmp_path / "auth",
        agent_api_key="write-secret-123",
        agent_readonly_key="read-secret-456",
    )
    async with (
        app_auth.router.lifespan_context(app_auth),
        AsyncClient(transport=ASGITransport(app=app_auth), base_url="https://seo.example.com") as client,
    ):
        assert (await client.get("/api/v1/agent/projects")).status_code == 401
        assert (
            await client.get(
                "/api/v1/agent/projects", headers={"Authorization": "Bearer wrong-key"}
            )
        ).status_code == 401

        # Read-only key via X-API-Key
        r_ro = await client.get(
            "/api/v1/agent/projects", headers={"X-API-Key": "read-secret-456"}
        )
        assert r_ro.status_code == 200

        # Read-only key cannot create project
        r_ro_write = await client.post(
            "/api/v1/agent/projects",
            headers={"Authorization": "Bearer read-secret-456"},
            json={"domain": "brand.com", "keywords": ["seo"]},
        )
        assert r_ro_write.status_code == 403

        # Write key succeeds
        r_rw = await client.post(
            "/api/v1/agent/projects",
            headers={"Authorization": "Bearer write-secret-123"},
            json={"domain": "brand.com", "keywords": ["seo"]},
        )
        assert r_rw.status_code == 201
        assert r_rw.json()["domain"] == "brand.com"

        # Dynamic guide reflects VPS/domain host & proto
        r_guide = await client.get(
            "/api/v1/agent/guide",
            headers={
                "Authorization": "Bearer write-secret-123",
                "X-Forwarded-Proto": "https",
                "X-Forwarded-Host": "tracker.myvps.io",
            },
        )
        assert r_guide.status_code == 200
        assert "https://tracker.myvps.io/mcp" in r_guide.text


async def test_rate_limit_enforced(tmp_path: Path) -> None:
    app = _make_app(
        tmp_path,
        agent_api_key="rl-key",
        agent_rate_limit_rpm=2,
        agent_expensive_rpm=2,
    )
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1:8080") as client,
    ):
        headers = {"Authorization": "Bearer rl-key"}
        assert (await client.get("/api/v1/agent/projects", headers=headers)).status_code == 200
        assert (await client.get("/api/v1/agent/projects", headers=headers)).status_code == 200
        r3 = await client.get("/api/v1/agent/projects", headers=headers)
        assert r3.status_code == 429
        assert "Retry-After" in r3.headers


async def test_serp_cache_content_brief_and_integrations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _make_app(tmp_path, agent_api_key="agent-key")
    serper_calls = 0

    async def fake_search_serper_page(**kwargs: Any):
        nonlocal serper_calls
        serper_calls += 1
        items = [
            SearchResultItem(
                rank=1,
                title="Rakip Rehber",
                domain="rakip.com",
                url="https://rakip.com/rehber",
                serp_type="organic",
            ),
            SearchResultItem(
                rank=2,
                title="Markam SEO Sayfası",
                domain="markam.com",
                url="https://markam.com/seo-rehberi",
                serp_type="organic",
            ),
        ]
        raw = {
            "organic": [
                {"link": "https://rakip.com/rehber", "snippet": "Rakip snippet metni"},
                {"link": "https://markam.com/seo-rehberi", "snippet": "Markam snippet metni"},
            ],
            "peopleAlsoAsk": [
                {"question": "SEO nasıl yapılır?", "snippet": "Kısa cevap", "title": "SSS", "link": "https://rakip.com"}
            ],
            "relatedSearches": [{"query": "teknik seo kontrol listesi"}],
            "answerBox": {"snippet": "Featured snippet"},
        }
        return 200, items, raw, 1, None

    async def fake_gsc_analytics(**kwargs: Any):
        return {
            "site_url": kwargs["site_url"],
            "start_date": "2026-12-01",
            "end_date": "2026-12-28",
            "dimensions": kwargs.get("dimensions") or ["query"],
            "totals": {"clicks": 120, "impressions": 3000, "ctr": 4.0, "avg_position": 6.4, "row_count": 1},
            "comparison": None,
            "rows": [{"query": "seo rehberi", "clicks": 120, "impressions": 3000, "ctr": 4.0, "position": 6.4}],
        }

    async def fake_ga4_report(**kwargs: Any):
        return {
            "property_id": "properties/123456",
            "report": kwargs["report"],
            "days": kwargs["days"],
            "totals": {"sessions": 450, "engagedSessions": 320, "totalUsers": 400, "conversions": 12.0},
            "row_count": 1,
            "rows": [{"landingPagePlusQueryString": "/seo-rehberi", "sessions": 450, "engagedSessions": 320, "totalUsers": 400, "conversions": 12.0}],
        }

    async def fake_ads_metrics(**kwargs: Any):
        return {
            "seo rehberi": {
                "search_volume": 2400,
                "competition": "MEDIUM",
                "competition_index": 48,
                "cpc_low": 1.25,
                "cpc_high": 4.5,
            }
        }

    async def fake_ads_ideas(**kwargs: Any):
        return [
            DiscoveredKeyword(
                keyword="seo içerik rehberi",
                source="google_ads",
                search_volume=880,
                competition="LOW",
                cpc_low=0.8,
                cpc_high=2.1,
            )
        ]

    monkeypatch.setattr(serp_service, "search_serper_page", fake_search_serper_page)
    monkeypatch.setattr(analytics_service, "query_gsc_analytics", fake_gsc_analytics)
    monkeypatch.setattr(analytics_service, "query_ga4_report", fake_ga4_report)
    monkeypatch.setattr(analytics_service, "fetch_keyword_historical_metrics", fake_ads_metrics)
    monkeypatch.setattr(analytics_service, "generate_keyword_ideas", fake_ads_ideas)

    headers = {"Authorization": "Bearer agent-key"}
    async with app.router.lifespan_context(app):
        # Seed project, rankings, serper pool key, and encrypted vault integrations
        async with app.state.db.session_factory() as session:
            await vault_service.add_google_api_key(
                session, GoogleApiKeyCreate(name="Main Serper", api_key="serper-super-secret-xyz")
            )
            oauth_sec = await vault_service.create_secret(
                session,
                VaultSecretCreate(
                    name="Google OAuth",
                    provider="google_oauth",
                    payload={
                        "client_id": "cid-123",
                        "client_secret": "ULTRA_SECRET_DO_NOT_LEAK",
                        "refresh_token": "REFRESH_SECRET_DO_NOT_LEAK",
                    },
                ),
            )
            ads_sec = await vault_service.create_secret(
                session,
                VaultSecretCreate(
                    name="Google Ads",
                    provider="google_ads",
                    payload={
                        "developer_token": "DEV_TOKEN_DO_NOT_LEAK",
                        "oauth_vault_id": oauth_sec.id,
                    },
                ),
            )
            await vault_service.save_domain_integration(
                session,
                "markam.com",
                DomainIntegrationUpdate(
                    gsc_vault_id=oauth_sec.id,
                    gsc_site_url="sc-domain:markam.com",
                    ga4_vault_id=oauth_sec.id,
                    ga4_property_id="properties/123456",
                    gads_vault_id=ads_sec.id,
                    gads_customer_id="1234567890",
                ),
            )
            await rankings_service.record_scan_results(
                session,
                domain="markam.com",
                engine="google",
                device="desktop",
                search_type="web",
                location="tr",
                language="tr",
                max_rank=30,
                results=[
                    KeywordRankResult(
                        keyword="seo rehberi",
                        engine="google",
                        found=True,
                        rank=4,
                        url="https://markam.com/seo-rehberi",
                        title="Markam SEO Rehberi",
                        top_competitors=[],
                        total_results_checked=10,
                        serp_features=SerpFeatures(featured_snippet=True),
                    )
                ],
            )

        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://127.0.0.1:8080"
        ) as client:
            await client.post(
                "/api/v1/agent/projects",
                headers=headers,
                json={"domain": "markam.com", "keywords": ["seo rehberi"]},
            )

            # 1. Instant SERP + TTL cache verification
            r1 = await client.post(
                "/api/v1/agent/serp/query",
                headers=headers,
                json={"keyword": "seo rehberi", "target_domain": "markam.com", "limit": 10},
            )
            assert r1.status_code == 200
            d1 = r1.json()
            assert d1["cached"] is False
            assert d1["target_found"] is True
            assert d1["target_rank"] == 2
            assert d1["people_also_ask"][0]["question"] == "SEO nasıl yapılır?"
            assert "teknik seo kontrol listesi" in d1["related_searches"]
            assert serper_calls == 1

            # Second identical call hits SQLite TTL cache (no new Serper API call)
            r2 = await client.post(
                "/api/v1/agent/serp/query",
                headers=headers,
                json={"keyword": "seo rehberi", "target_domain": "markam.com", "limit": 10},
            )
            assert r2.status_code == 200
            assert r2.json()["cached"] is True
            assert serper_calls == 1

            # 2. One-call SEO Content Brief bundle
            r_brief = await client.post(
                "/api/v1/agent/content-brief",
                headers=headers,
                json={"domain": "markam.com", "keyword": "seo rehberi"},
            )
            assert r_brief.status_code == 200
            brief = r_brief.json()
            assert brief["serp"]["target_rank"] == 2
            assert brief["brand_ranking"]["tracked"] is True
            assert brief["gsc"]["totals"]["clicks"] == 120
            assert brief["google_ads"]["metrics"][0]["search_volume"] == 2400

            # 3. GA4 template query & Zero-Secret leak assertion across payloads
            r_ga4 = await client.post(
                "/api/v1/agent/integrations/markam.com/ga4",
                headers=headers,
                json={"report": "organic_landing_pages", "days": 28},
            )
            assert r_ga4.status_code == 200
            assert r_ga4.json()["totals"]["sessions"] == 450

            combined_text = r1.text + r_brief.text + r_ga4.text
            for secret_val in (
                "serper-super-secret-xyz",
                "ULTRA_SECRET_DO_NOT_LEAK",
                "REFRESH_SECRET_DO_NOT_LEAK",
                "DEV_TOKEN_DO_NOT_LEAK",
            ):
                assert secret_val not in combined_text


async def test_mcp_streamable_http_protocol_and_tools(tmp_path: Path) -> None:
    app = _make_app(
        tmp_path,
        agent_api_key="mcp-write-key",
        agent_readonly_key="mcp-read-key",
    )
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="https://custom-vps.example.com") as client,
    ):
        mcp_headers = {
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        }
        # Missing auth -> 401
        r_unauth = await client.post(
            "/mcp",
            headers=mcp_headers,
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
        )
        assert r_unauth.status_code == 401

        # List tools with custom Host header (verifying VPS/domain support)
        r_tools = await client.post(
            "/mcp",
            headers={**mcp_headers, "Authorization": "Bearer mcp-write-key"},
            json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        )
        assert r_tools.status_code == 200
        tools_payload = r_tools.json()
        tool_names = {t["name"] for t in tools_payload["result"]["tools"]}
        assert {
            "manage_projects",
            "get_brand_overview",
            "get_brand_rankings",
            "get_rank_changes",
            "get_keyword_history",
            "serp_lookup",
            "get_keyword_metrics",
            "get_content_brief_data",
            "query_gsc",
            "query_ga4",
            "query_google_ads",
            "manage_keywords",
            "manage_scanner",
            "manage_scheduler",
            "manage_indexnow",
            "manage_backlinks_and_system",
        }.issubset(tool_names)

        # Call write tool via write key -> succeeds
        r_create = await client.post(
            "/mcp",
            headers={**mcp_headers, "Authorization": "Bearer mcp-write-key"},
            json={
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "manage_projects",
                    "arguments": {"action": "create", "domain": "mcpbrand.com", "keywords": ["ai seo"]},
                },
            },
        )
        assert r_create.status_code == 200
        assert r_create.json()["result"]["isError"] is False

        # Call write tool via read-only key -> tool returns permission error
        r_denied = await client.post(
            "/mcp",
            headers={**mcp_headers, "Authorization": "Bearer mcp-read-key"},
            json={
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "manage_projects",
                    "arguments": {"action": "delete", "domain": "mcpbrand.com"},
                },
            },
        )
        assert r_denied.status_code == 200
        assert r_denied.json()["result"]["isError"] is True

        # Call read tool via read-only key -> succeeds
        r_list = await client.post(
            "/mcp",
            headers={**mcp_headers, "Authorization": "Bearer mcp-read-key"},
            json={
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {"name": "manage_projects", "arguments": {"action": "list"}},
            },
        )
        assert r_list.status_code == 200
        assert r_list.json()["result"]["isError"] is False
        assert "mcpbrand.com" in r_list.text
