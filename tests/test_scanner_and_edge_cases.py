"""Tests for ScanOrchestrator state machine, WebSocket snapshot, legacy migration, and edge cases."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient

from crawl4ai_tracker.adapters.engines.base import KeywordRankResult, SearchResultItem, SerpFeatures
from crawl4ai_tracker.core.migrate_legacy import migrate_legacy_reports
from crawl4ai_tracker.main import create_app
from crawl4ai_tracker.modules.scanner.engine_runner import EngineScanRunner


@pytest.fixture
async def api_env(tmp_path: Path):
    db_file = tmp_path / "scanner_test.db"
    app = create_app(
        database_url=f"sqlite+aiosqlite:///{db_file.as_posix()}",
        enable_scheduler=False,
    )
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            yield client, app, tmp_path


async def test_scanner_orchestrator_end_to_end_with_mock_runner(api_env, monkeypatch) -> None:
    client, _app, _tmp = api_env

    async def fake_run(self, *, on_progress=None, should_stop=None):
        results = []
        for idx, kw in enumerate(self.keywords, 1):
            if should_stop and should_stop():
                break
            res = KeywordRankResult(
                keyword=kw,
                engine=self.engine.name,
                found=True,
                rank=idx,
                url=f"https://{self.domain}/{kw.replace(' ', '-')}",
                title=f"{kw} title",
                top_competitors=[
                    SearchResultItem(rank=idx + 1, title="Rival", domain="rival.com", url="https://rival.com")
                ],
                total_results_checked=10,
                search_type=self.search_type,
                serp_features=SerpFeatures(maps=True, maps_position=1),
            )
            results.append(res)
            if on_progress:
                await on_progress(idx, len(self.keywords), kw, res)
        return results

    monkeypatch.setattr(EngineScanRunner, "run", fake_run)

    await client.post("/api/v1/projects", json={"domain": "scanme.com", "keywords": ["kw one", "kw two"]})
    start_resp = await client.post(
        "/api/v1/scanner/start",
        json={
            "domain": "scanme.com",
            "engines": ["duckduckgo"],
            "devices": ["desktop"],
            "keywords": ["kw one", "kw two"],
        },
    )
    assert start_resp.status_code == 200
    assert start_resp.json()["domain"] == "scanme.com"

    # Wait briefly for background mocked task to finish
    for _ in range(30):
        st = (await client.get("/api/v1/scanner/status")).json()
        if not st["is_scanning"]:
            break
        await asyncio.sleep(0.05)

    final_st = (await client.get("/api/v1/scanner/status")).json()
    assert final_st["state"] == "idle"
    assert final_st["completed_steps"] == 2
    assert len(final_st["logs"]) == 2

    # Verify rankings were persisted to SQLite
    rankings = (
        await client.get("/api/v1/projects/scanme.com/rankings?engine=duckduckgo&search_type=web")
    ).json()
    assert rankings["ranked_count"] == 2
    assert rankings["top3_count"] == 2

    # Verify clear logs resets log buffer
    cleared = (await client.post("/api/v1/scanner/clear")).json()
    assert cleared["logs"] == []


async def test_legacy_reports_migration_is_idempotent(api_env) -> None:
    _client, app, tmp_path = api_env
    reports_dir = tmp_path / "legacy_reports"
    dom_dir = reports_dir / "legacy-site.com"
    dom_dir.mkdir(parents=True)
    (dom_dir / "keywords.txt").write_text("beton silim\nepoksi zemin\n", encoding="utf-8")
    (dom_dir / "excluded_keywords.txt").write_text("ucuz beton\n", encoding="utf-8")
    (dom_dir / "schedule.json").write_text(
        json.dumps({"enabled": True, "engine": "google", "interval_hours": 12}),
        encoding="utf-8",
    )

    async with app.state.db.session_factory() as session:
        first = await migrate_legacy_reports(session, reports_dir)
        second = await migrate_legacy_reports(session, reports_dir)

    assert first == {"projects": 1, "keywords": 3, "schedules": 1}
    assert second == {"projects": 0, "keywords": 0, "schedules": 0}


async def test_delete_cascades_and_error_handling(api_env) -> None:
    client, _app, _tmp = api_env

    # Invalid domain rejected with 422
    bad = await client.post("/api/v1/projects", json={"domain": "invalid", "keywords": []})
    assert bad.status_code == 422

    # Missing project overview returns 404
    missing = await client.get("/api/v1/projects/nope.example/overview")
    assert missing.status_code == 404

    # Create project + vault secret + domain integration, then delete vault secret -> FK cleared
    await client.post("/api/v1/projects", json={"domain": "cleanme.org", "keywords": ["a"]})
    secret = (
        await client.post(
            "/api/v1/vault/secrets",
            json={"name": "S1", "provider": "cliproxy", "payload": {"base_url": "http://127.0.0.1:8317/v1"}},
        )
    ).json()
    await client.put(
        "/api/v1/projects/cleanme.org/integrations",
        json={"llm_vault_id": secret["id"], "llm_model": "test-model"},
    )
    del_sec = await client.delete(f"/api/v1/vault/secrets/{secret['id']}")
    assert del_sec.status_code == 200
    integ = (await client.get("/api/v1/projects/cleanme.org/integrations")).json()
    assert integ["llm_vault_id"] is None

    # Delete project removes it cleanly
    del_proj = await client.delete("/api/v1/projects/cleanme.org")
    assert del_proj.status_code == 200
    projects = (await client.get("/api/v1/projects")).json()
    assert all(p["domain"] != "cleanme.org" for p in projects)


def test_websocket_events_initial_snapshot(tmp_path: Path) -> None:
    db_file = tmp_path / "ws_test.db"
    app = create_app(
        database_url=f"sqlite+aiosqlite:///{db_file.as_posix()}",
        enable_scheduler=False,
    )
    with TestClient(app) as sync_client, sync_client.websocket_connect("/ws/events") as ws:
        msg = ws.receive_json()
        assert msg["type"] == "scan.snapshot"
        assert msg["status"]["state"] == "idle"


async def test_parallel_engines_and_exact_captcha_resume(api_env, monkeypatch) -> None:
    from crawl4ai_tracker.adapters.browser import google_session
    from crawl4ai_tracker.modules.scanner import orchestrator as orch_mod

    client, app, _tmp = api_env
    executed: list[tuple[str, str, list[str]]] = []
    block_once = {"triggered": False}

    async def fake_run(self, *, on_progress=None, should_stop=None):
        executed.append((self.engine.name, self.device, list(self.keywords)))
        results = []
        for idx, kw in enumerate(self.keywords, 1):
            if (
                self.engine.name == "google"
                and self.device == "mobile"
                and kw == "kw two"
                and not block_once["triggered"]
            ):
                block_once["triggered"] = True
                self.captcha_blocked = True
                self.blocked_keyword = kw
                results.append(
                    KeywordRankResult(
                        keyword=kw,
                        engine="google",
                        found=False,
                        rank=None,
                        url=None,
                        title="⛔ Google CAPTCHA engeli",
                        top_competitors=[],
                        total_results_checked=0,
                        search_type=self.search_type,
                    )
                )
                break
            res = KeywordRankResult(
                keyword=kw,
                engine=self.engine.name,
                found=True,
                rank=idx,
                url=f"https://{self.domain}/{kw.replace(' ', '-')}",
                title=kw,
                top_competitors=[],
                total_results_checked=10,
                search_type=self.search_type,
            )
            results.append(res)
            if on_progress:
                await on_progress(idx, len(self.keywords), kw, res)
        return results

    monkeypatch.setattr(EngineScanRunner, "run", fake_run)
    await client.post("/api/v1/projects", json={"domain": "parallel.com", "keywords": ["kw one", "kw two"]})

    resp = await client.post(
        "/api/v1/scanner/start",
        json={
            "domain": "parallel.com",
            "engines": ["google", "duckduckgo"],
            "devices": ["desktop", "mobile"],
            "keywords": ["kw one", "kw two"],
        },
    )
    assert resp.status_code == 200

    for _ in range(40):
        st = (await client.get("/api/v1/scanner/status")).json()
        if st["paused_for_captcha"]:
            break
        await asyncio.sleep(0.05)

    paused = (await client.get("/api/v1/scanner/status")).json()
    assert paused["paused_for_captcha"] is True
    assert paused["blocked_keyword"] == "kw two"
    # Only the exact remaining Google mobile keyword must be queued (no desktop or DDG replay!)
    assert app.state.scanner._paused_context["jobs"] == [
        {"engine": "google", "device": "mobile", "keywords": ["kw two"]}
    ]

    # Resolve must fail cleanly with 409 if local CAPTCHA browser is still open
    monkeypatch.setattr(orch_mod, "is_captcha_browser_open", lambda: True)
    still_open = await client.post("/api/v1/scanner/captcha/resolve")
    assert still_open.status_code == 409

    # Once closed and healthy, resume runs ONLY the remaining Google mobile keyword
    monkeypatch.setattr(orch_mod, "is_captcha_browser_open", lambda: False)

    async def fake_healthy(self, force_check=False, test_url=None, language="tr"):
        return True

    monkeypatch.setattr(google_session.GoogleSessionChecker, "is_healthy", fake_healthy)
    monkeypatch.setattr(orch_mod, "send_resolved_alert", lambda: True)

    resumed = await client.post("/api/v1/scanner/captcha/resolve")
    assert resumed.status_code == 200
    assert resumed.json()["resumed"] is True

    for _ in range(40):
        st = (await client.get("/api/v1/scanner/status")).json()
        if not st["is_scanning"] and not st["paused_for_captcha"]:
            break
        await asyncio.sleep(0.05)

    assert ("google", "mobile", ["kw two"]) in executed
    # google desktop must have run only once (never replayed on resume)
    assert sum(1 for eng, dev, _ in executed if eng == "google" and dev == "desktop") == 1
    assert sum(1 for eng, dev, _ in executed if eng == "duckduckgo") == 2


async def test_google_api_pool_early_exit_and_captcha_detection(api_env, monkeypatch) -> None:
    from crawl4ai_tracker.adapters.engines import get_engine
    from crawl4ai_tracker.modules.scanner import engine_runner as er_mod

    client, app, _tmp = api_env
    await client.post(
        "/api/v1/settings/google-keys",
        json={"name": "K1", "api_key": "AIzaSyTestEarlyExit", "cx": "cx999", "daily_limit": 100},
    )

    calls: list[int] = []

    async def fake_cse_page(*, start_idx: int, **kwargs):
        calls.append(start_idx)
        return (
            200,
            [
                SearchResultItem(rank=1, title="R1", domain="a.com", url="https://a.com"),
                SearchResultItem(rank=2, title="Target", domain="betonax.com", url="https://betonax.com"),
                SearchResultItem(rank=3, title="R3", domain="b.com", url="https://b.com"),
                SearchResultItem(rank=4, title="R4", domain="c.com", url="https://c.com"),
                SearchResultItem(rank=5, title="R5", domain="d.com", url="https://d.com"),
            ],
            None,
        )

    monkeypatch.setattr(er_mod, "search_google_cse_page", fake_cse_page)
    runner = EngineScanRunner(
        db=app.state.db,
        engine=get_engine("google"),
        domain="betonax.com",
        keywords=["mikro beton"],
        max_rank=30,
    )
    res = await runner._try_google_api_pool("mikro beton")
    assert res is not None
    assert res.found is True
    assert res.rank == 2
    assert calls == [1]  # Early exit stopped before start_idx=11 or 21!

    # False-positive CAPTCHA guard: real SERP DOM with HTTP 200 must NOT trigger CAPTCHA
    assert runner._is_google_captcha('<div id="rso"><div class="tF2Cxc">ok</div></div>', 200) is False
    assert runner._is_google_captcha("<html>blocked</html>", 200, "https://www.google.com/sorry/index") is True


async def test_live_per_keyword_persistence_and_active_targets(api_env, monkeypatch) -> None:
    client, _app, _tmp = api_env
    gate = asyncio.Event()
    started_second = asyncio.Event()

    async def fake_run(self, *, on_progress=None, should_stop=None):
        results = []
        for idx, kw in enumerate(self.keywords, 1):
            if self.on_start:
                await self.on_start(idx, len(self.keywords), kw)
            if idx == 2:
                started_second.set()
                await gate.wait()
            res = KeywordRankResult(
                keyword=kw,
                engine=self.engine.name,
                found=True,
                rank=idx,
                url=f"https://{self.domain}/{idx}",
                title=kw,
                top_competitors=[],
                total_results_checked=10,
                search_type=self.search_type,
            )
            results.append(res)
            if on_progress:
                await on_progress(idx, len(self.keywords), kw, res)
        return results

    monkeypatch.setattr(EngineScanRunner, "run", fake_run)
    await client.post("/api/v1/projects", json={"domain": "liveview.com", "keywords": ["alpha", "beta"]})
    await client.post(
        "/api/v1/scanner/start",
        json={"domain": "liveview.com", "engines": ["bing"], "devices": ["desktop"], "keywords": ["alpha", "beta"]},
    )

    await asyncio.wait_for(started_second.wait(), timeout=3.0)

    # While "beta" is actively scanning, "alpha" must ALREADY be persisted in /rankings
    # and "beta" must appear in status.active_targets!
    mid_status = (await client.get("/api/v1/scanner/status")).json()
    assert mid_status["is_scanning"] is True
    assert any(t["keyword"] == "beta" and t["engine"] == "bing" for t in mid_status["active_targets"])

    mid_rankings = (
        await client.get("/api/v1/projects/liveview.com/rankings?engine=bing&search_type=web")
    ).json()
    by_kw = {it["keyword"]: it for it in mid_rankings["items"]}
    assert by_kw["alpha"]["rank"] == 1
    assert by_kw["beta"]["rank"] is None

    # Release "beta" and confirm both finish with active_targets cleared
    gate.set()
    for _ in range(40):
        st = (await client.get("/api/v1/scanner/status")).json()
        if not st["is_scanning"]:
            break
        await asyncio.sleep(0.05)

    end_status = (await client.get("/api/v1/scanner/status")).json()
    assert end_status["active_targets"] == []
    end_rankings = (
        await client.get("/api/v1/projects/liveview.com/rankings?engine=bing&search_type=web")
    ).json()
    assert end_rankings["ranked_count"] == 2
