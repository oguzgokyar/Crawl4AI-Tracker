"""End-to-end async API tests for Crawl4AI Tracker v2 (FastAPI + SQLite WAL + SPA routes)."""

from __future__ import annotations

from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from crawl4ai_tracker.adapters.engines.base import KeywordRankResult, SearchResultItem, SerpFeatures
from crawl4ai_tracker.main import create_app
from crawl4ai_tracker.modules.rankings import service as rankings_service
from crawl4ai_tracker.modules.scheduler import service as scheduler_service


@pytest.fixture
async def api_client(tmp_path: Path):
    db_file = tmp_path / "test_tracker.db"
    app = create_app(
        database_url=f"sqlite+aiosqlite:///{db_file.as_posix()}",
        enable_scheduler=False,
    )
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            yield client, app


async def test_projects_rankings_matrix_and_exports(api_client) -> None:
    client, app = api_client

    # Create project
    resp = await client.post(
        "/api/v1/projects",
        json={"domain": "https://www.Example.com/", "keywords": ["seo tool", "rank tracker"]},
    )
    assert resp.status_code == 201
    proj = resp.json()
    assert proj["domain"] == "example.com"
    assert proj["keywords_count"] == 2

    # Seed scan results directly via service layer
    async with app.state.db.session_factory() as session:
        await rankings_service.record_scan_results(
            session,
            domain="example.com",
            engine="google",
            device="desktop",
            search_type="web",
            location="tr",
            language="tr",
            max_rank=30,
            results=[
                KeywordRankResult(
                    keyword="seo tool",
                    engine="google",
                    found=True,
                    rank=3,
                    url="https://example.com/seo-tool",
                    title="SEO Tool",
                    top_competitors=[
                        SearchResultItem(rank=1, title="Comp 1", domain="comp1.com", url="https://comp1.com")
                    ],
                    total_results_checked=10,
                    serp_features=SerpFeatures(ai_overview=True, featured_snippet=True),
                ),
                KeywordRankResult(
                    keyword="rank tracker",
                    engine="google",
                    found=False,
                    rank=None,
                    url=None,
                    title=None,
                    top_competitors=[],
                    total_results_checked=10,
                ),
            ],
        )

    # Rankings query
    r_resp = await client.get("/api/v1/projects/example.com/rankings?engine=google&search_type=web")
    assert r_resp.status_code == 200
    r_data = r_resp.json()
    assert r_data["top3_count"] == 1
    assert r_data["ranked_count"] == 1
    assert r_data["items"][0]["keyword"] == "seo tool"
    assert r_data["items"][0]["serp_features"]["ai_overview"] is True

    # Overview KPIs
    ov = (await client.get("/api/v1/projects/example.com/overview")).json()
    assert ov["project"]["top3_count"] == 1
    assert ov["project"]["visibility_score"] > 0

    # Add mobile scan results to verify matrix picks the best rank across desktop & mobile
    async with app.state.db.session_factory() as session:
        await rankings_service.record_scan_results(
            session,
            domain="example.com",
            engine="google",
            device="mobile",
            search_type="web",
            location="tr",
            language="tr",
            max_rank=30,
            results=[
                KeywordRankResult(
                    keyword="seo tool",
                    engine="google",
                    found=True,
                    rank=7,  # worse than desktop rank=3 -> desktop 3 must win
                    url="https://example.com/seo-tool",
                    title="SEO Tool Mobile",
                    top_competitors=[],
                    total_results_checked=10,
                ),
                KeywordRankResult(
                    keyword="rank tracker",
                    engine="google",
                    found=True,
                    rank=2,  # desktop was None -> mobile 2 must win
                    url="https://example.com/rank-tracker",
                    title="Rank Tracker Mobile",
                    top_competitors=[],
                    total_results_checked=10,
                ),
            ],
        )

    # Cross-engine matrix (one column per engine, best rank across desktop & mobile)
    mat = (await client.get("/api/v1/projects/example.com/matrix?search_type=web")).json()
    assert mat["slots"] == ["google"]
    assert all("_desktop" not in s and "_mobile" not in s for s in mat["slots"])
    assert len(mat["rows"]) == 2
    by_kw = {r["keyword"]: r["cells"]["google"]["rank"] for r in mat["rows"]}
    assert by_kw["seo tool"] == 3
    assert by_kw["rank tracker"] == 2

    # Keyword detail (now has both desktop and mobile slots)
    kd = (await client.get("/api/v1/projects/example.com/rankings/keyword?keyword=seo+tool")).json()
    assert len(kd["latest_by_slot"]) == 2
    assert {s["rank"] for s in kd["latest_by_slot"]} == {3, 7}

    # CSV and Markdown exports
    csv_resp = await client.get("/api/v1/projects/example.com/export/csv?engine=google")
    assert csv_resp.status_code == 200
    assert "seo tool" in csv_resp.text

    md_resp = await client.get("/api/v1/projects/example.com/export/md?engine=google")
    assert md_resp.status_code == 200
    assert "# example.com" in md_resp.text


async def test_keywords_vault_scheduler_and_indexnow(api_client) -> None:
    client, app = api_client
    await client.post("/api/v1/projects", json={"domain": "demo.io", "keywords": ["alpha"]})

    # Keywords pool update
    kw_resp = await client.put(
        "/api/v1/projects/demo.io/keywords",
        json={"keywords": ["alpha", "beta"], "excluded": ["gamma"]},
    )
    assert kw_resp.status_code == 200
    assert kw_resp.json()["keywords"] == ["alpha", "beta"]
    assert kw_resp.json()["excluded"] == ["gamma"]

    # Schedule save + atomic claim
    sched_resp = await client.put(
        "/api/v1/projects/demo.io/schedule",
        json={
            "enabled": True,
            "engine": "duckduckgo",
            "device": "desktop",
            "schedule_mode": "interval",
            "interval_hours": 12,
            "timezone": "Europe/Istanbul",
            "weekdays": [0, 1, 2, 3, 4, 5, 6],
            "window_enabled": False,
        },
    )
    assert sched_resp.status_code == 200
    assert sched_resp.json()["enabled"] is True

    async with app.state.db.session_factory() as session:
        claimed = await scheduler_service.claim_due_schedule(session)
        assert claimed is not None
        sched_out, token = claimed
        assert sched_out.domain == "demo.io"
        # Second claim must return None while claimed
        assert await scheduler_service.claim_due_schedule(session) is None
        await scheduler_service.finish_schedule(session, "demo.io", token, "completed")

    # Vault create & mask
    v_resp = await client.post(
        "/api/v1/vault/secrets",
        json={
            "name": "Local LLM",
            "provider": "cliproxy",
            "payload": {"base_url": "http://127.0.0.1:8317/v1", "api_key": "sk-secret-value-1234"},
        },
    )
    assert v_resp.status_code == 201
    secret = v_resp.json()
    assert "sk-secret-value-1234" not in str(secret["summary"])
    assert secret["summary"]["has_api_key"] is True

    # Domain integration mapping
    int_resp = await client.put(
        "/api/v1/projects/demo.io/integrations",
        json={"llm_vault_id": secret["id"], "llm_model": "gpt-4o-mini"},
    )
    assert int_resp.status_code == 200
    assert int_resp.json()["llm_vault_id"] == secret["id"]

    # IndexNow key generation
    in_resp = await client.get("/api/v1/projects/demo.io/indexnow/key")
    assert in_resp.status_code == 200
    assert len(in_resp.json()["api_key"]) == 32

    # Serper.dev API Pool
    gk_resp = await client.post(
        "/api/v1/settings/google-keys",
        json={"name": "Serper Key 1", "api_key": "serper-test-key-123456", "daily_limit": 2500},
    )
    assert gk_resp.status_code == 201
    pool = (await client.get("/api/v1/settings/google-keys")).json()
    assert pool["total_keys"] == 1
    assert pool["total_remaining"] == 2500


async def test_system_health_and_dedicated_spa_routes(api_client) -> None:
    client, _ = api_client

    meta = (await client.get("/api/v1/system/meta")).json()
    engine_ids = [e["id"] for e in meta["engines"]]
    assert {"google", "bing", "yandex", "duckduckgo"}.issubset(set(engine_ids))

    health = (await client.get("/api/v1/system/health")).json()
    assert "checks" in health

    # Dedicated deep-link URLs must resolve cleanly via SPA history fallback (never 404)
    for route in (
        "/projects",
        "/projects/betonax.com/overview",
        "/projects/betonax.com/rankings?engine=google",
        "/settings/vault",
        "/settings/system",
    ):
        r = await client.get(route)
        assert r.status_code == 200

    # Unknown API paths must still return 404 JSON
    missing = await client.get("/api/v1/does-not-exist")
    assert missing.status_code == 404


async def test_cliproxy_probe_relevance_scoring_and_matrix_ads(api_client, monkeypatch) -> None:
    from crawl4ai_tracker.adapters.connectors.llm_relevance import parse_relevance_scores_json
    from crawl4ai_tracker.modules.keywords import service as kw_service
    from crawl4ai_tracker.modules.rankings import matrix_ads
    from crawl4ai_tracker.modules.vault import router as vault_router

    client, app = api_client

    # Unit check for LLM relevance JSON parser
    parsed = parse_relevance_scores_json(
        '```json\n{"scores":[{"keyword":"mikro beton","score":10,"reason":"Ana ürün"},'
        '{"keyword":"spam bahis","score":1,"reason":"Alakasız"}]}\n```'
    )
    assert parsed["mikro beton"]["score"] == 10
    assert parsed["spam bahis"]["score"] == 1

    # 1. Probe CLIProxyAPI models
    async def fake_probe(base_url: str, api_key: str = "") -> list[dict[str, str]]:
        assert "8317" in base_url
        return [
            {"id": "gemini-2.5-flash", "owned_by": "google"},
            {"id": "gemini-2.5-pro", "owned_by": "google"},
        ]

    monkeypatch.setattr(vault_router, "probe_cliproxy_models", fake_probe)
    probe_resp = await client.post(
        "/api/v1/vault/cliproxy/probe-models",
        json={"base_url": "http://127.0.0.1:8317/v1", "api_key": ""},
    )
    assert probe_resp.status_code == 200
    assert probe_resp.json()["models"] == ["gemini-2.5-flash", "gemini-2.5-pro"]
    assert probe_resp.json()["entries"][0]["owned_by"] == "google"

    # Setup project, keywords, Vault secrets, and domain integrations
    assert (await client.post("/api/v1/projects", json={"domain": "betonax.com"})).status_code == 201
    await client.put(
        "/api/v1/projects/betonax.com/keywords",
        json={"keywords": ["mikro beton", "mikro çimento"], "excluded": []},
    )
    llm_secret = (
        await client.post(
            "/api/v1/vault/secrets",
            json={
                "name": "CLIProxy",
                "provider": "cliproxy",
                "payload": {
                    "base_url": "http://127.0.0.1:8317/v1",
                    "default_model": "gemini-2.5-flash",
                },
            },
        )
    ).json()
    ads_secret = (
        await client.post(
            "/api/v1/vault/secrets",
            json={
                "name": "Ads",
                "provider": "google_ads",
                "payload": {"developer_token": "dev-tok-123"},
            },
        )
    ).json()
    await client.put(
        "/api/v1/projects/betonax.com/integrations",
        json={
            "llm_vault_id": llm_secret["id"],
            "llm_model": "gemini-2.5-flash",
            "gads_vault_id": ads_secret["id"],
            "gads_customer_id": "6709994651",
        },
    )

    # Seed GSC discoveries and run LLM relevance scoring
    async with app.state.db.session_factory() as session:
        await kw_service._save_discoveries(
            session,
            "betonax.com",
            "gsc",
            [
                {"keyword": "mikro beton", "metrics": {"clicks": 5, "impressions": 400}},
                {"keyword": "betonr.space -beton888", "metrics": {"clicks": 4, "impressions": 1200}},
            ],
        )

    async def fake_score(**kwargs) -> dict[str, object]:
        return {
            "model": "gemini-2.5-flash",
            "batches_used": 1,
            "pages_scanned": 2,
            "scores": {
                "mikro beton": {"score": 10, "reason": "Doğrudan ana ürün"},
                "betonr.space -beton888": {"score": 1, "reason": "Spam bahis sorgusu"},
            },
        }

    monkeypatch.setattr(kw_service, "score_keywords_relevance", fake_score)
    rel_resp = await client.post(
        "/api/v1/projects/betonax.com/keywords/discover/score-relevance",
        json={"source": "gsc"},
    )
    assert rel_resp.status_code == 200
    rel_body = rel_resp.json()
    assert rel_body["scored_count"] == 2
    by_kw = {d["keyword"]: d["metrics"] for d in rel_body["discoveries"]}
    assert by_kw["mikro beton"]["relevance_score"] == 10
    assert by_kw["betonr.space -beton888"]["relevance_score"] == 1

    # Re-saving GSC metrics must preserve existing relevance scores
    async with app.state.db.session_factory() as session:
        await kw_service._save_discoveries(
            session,
            "betonax.com",
            "gsc",
            [{"keyword": "mikro beton", "metrics": {"clicks": 8, "impressions": 450}}],
        )
    discs = (
        await client.get("/api/v1/projects/betonax.com/keywords/discoveries?source=gsc")
    ).json()
    refreshed_mb = next(d for d in discs if d["keyword"] == "mikro beton")
    assert refreshed_mb["metrics"]["clicks"] == 8
    assert refreshed_mb["metrics"]["relevance_score"] == 10

    # 3. Matrix Google Ads live refresh
    async def fake_hist(**kwargs) -> dict[str, dict[str, object]]:
        return {
            "mikro beton": {
                "search_volume": 480,
                "competition": "MEDIUM",
                "competition_index": 55,
                "cpc_low": 4.25,
                "cpc_high": 15.8,
            },
            "mikro çimento": {
                "search_volume": 390,
                "competition": "HIGH",
                "competition_index": 82,
                "cpc_low": 2.99,
                "cpc_high": 18.39,
            },
        }

    monkeypatch.setattr(matrix_ads, "fetch_keyword_historical_metrics", fake_hist)
    ref_resp = await client.post("/api/v1/projects/betonax.com/matrix/refresh-ads")
    assert ref_resp.status_code == 200
    assert ref_resp.json()["matched_count"] == 2

    mat_resp = await client.get("/api/v1/projects/betonax.com/matrix")
    assert mat_resp.status_code == 200
    mat = mat_resp.json()
    assert mat["ads_last_updated"] is not None
    rows_by_kw = {r["keyword"]: r for r in mat["rows"]}
    assert rows_by_kw["mikro beton"]["ads_metrics"]["search_volume"] == 480
    assert rows_by_kw["mikro çimento"]["ads_metrics"]["cpc_high"] == 18.39


async def test_project_movers_periods_engines_and_full_list(api_client) -> None:
    from crawl4ai_tracker.core.models import Ranking

    client, app = api_client
    kws = [f"kw-{i}" for i in range(1, 9)] + ["drop-one", "bing-rise", "excluded-kw"]
    await client.post("/api/v1/projects", json={"domain": "movers.test", "keywords": kws})
    await client.put(
        "/api/v1/projects/movers.test/keywords",
        json={"keywords": [k for k in kws if k != "excluded-kw"], "excluded": ["excluded-kw"]},
    )

    # Seed historical rankings across 30 days:
    # - kw-1..kw-8 (8 items -> must NOT be truncated to 5!):
    #   day -29: rank 25 -> day -7: rank 15 -> day -1: rank 10 -> today: rank 9 (+1 daily, +6 weekly, +16 monthly)
    # - drop-one: day -1: rank 4 -> today: rank 5 (-1 daily loser)
    # - bing-rise (bing): day -1: rank 12 -> today: rank 10 (+2 daily on bing)
    # - excluded-kw: day -1: rank 20 -> today: rank 1 (must be excluded from movers)
    async with app.state.db.session_factory() as session:
        rows: list[Ranking] = []
        for idx in range(1, 9):
            kw = f"kw-{idx}"
            rows.extend(
                [
                    Ranking(domain="movers.test", keyword=kw, engine="google", device="desktop", search_type="web", found=True, rank=25, scanned_at="2026-12-01 12:00:00"),
                    Ranking(domain="movers.test", keyword=kw, engine="google", device="desktop", search_type="web", found=True, rank=15, scanned_at="2026-12-23 12:00:00"),
                    Ranking(domain="movers.test", keyword=kw, engine="google", device="desktop", search_type="web", found=True, rank=10, scanned_at="2026-12-29 12:00:00"),
                    Ranking(domain="movers.test", keyword=kw, engine="google", device="desktop", search_type="web", found=True, rank=9, scanned_at="2026-12-30 12:00:00"),
                ]
            )
        rows.extend(
            [
                Ranking(domain="movers.test", keyword="drop-one", engine="google", device="desktop", search_type="web", found=True, rank=4, scanned_at="2026-12-29 12:00:00"),
                Ranking(domain="movers.test", keyword="drop-one", engine="google", device="desktop", search_type="web", found=True, rank=5, scanned_at="2026-12-30 12:00:00"),
                Ranking(domain="movers.test", keyword="bing-rise", engine="bing", device="desktop", search_type="web", found=True, rank=12, scanned_at="2026-12-29 12:00:00"),
                Ranking(domain="movers.test", keyword="bing-rise", engine="bing", device="desktop", search_type="web", found=True, rank=10, scanned_at="2026-12-30 12:00:00"),
                Ranking(domain="movers.test", keyword="excluded-kw", engine="google", device="desktop", search_type="web", found=True, rank=20, scanned_at="2026-12-29 12:00:00"),
                Ranking(domain="movers.test", keyword="excluded-kw", engine="google", device="desktop", search_type="web", found=True, rank=1, scanned_at="2026-12-30 12:00:00"),
            ]
        )
        session.add_all(rows)
        await session.commit()

    # 1. Daily + all engines: 8 google (+1) + 1 bing (+2) = 9 gainers, 1 loser (-1), excluded omitted
    daily_all = (await client.get("/api/v1/projects/movers.test/movers?period=daily&engine=all")).json()
    assert daily_all["total_gainers"] == 9
    assert len(daily_all["gainers"]) == 9
    assert daily_all["gainers"][0]["keyword"] == "bing-rise"
    assert daily_all["gainers"][0]["delta"] == 2
    assert all(m["keyword"] != "excluded-kw" for m in daily_all["gainers"])
    assert daily_all["total_losers"] == 1
    assert daily_all["losers"][0]["keyword"] == "drop-one"
    assert daily_all["losers"][0]["delta"] == -1

    # 2. Engine filter: google only vs bing only
    daily_google = (await client.get("/api/v1/projects/movers.test/movers?period=daily&engine=google")).json()
    assert daily_google["total_gainers"] == 8
    assert all(m["engine"] == "google" and m["delta"] == 1 for m in daily_google["gainers"])

    daily_bing = (await client.get("/api/v1/projects/movers.test/movers?period=daily&engine=bing")).json()
    assert daily_bing["total_gainers"] == 1
    assert daily_bing["gainers"][0]["keyword"] == "bing-rise"
    assert daily_bing["total_losers"] == 0

    # 3. Weekly vs Monthly deltas for kw-1
    weekly = (await client.get("/api/v1/projects/movers.test/movers?period=weekly&engine=google")).json()
    kw1_w = next(m for m in weekly["gainers"] if m["keyword"] == "kw-1")
    assert kw1_w["prev_rank"] == 15
    assert kw1_w["rank"] == 9
    assert kw1_w["delta"] == 6

    monthly = (await client.get("/api/v1/projects/movers.test/movers?period=monthly&engine=google")).json()
    kw1_m = next(m for m in monthly["gainers"] if m["keyword"] == "kw-1")
    assert kw1_m["prev_rank"] == 25
    assert kw1_m["rank"] == 9
    assert kw1_m["delta"] == 16
