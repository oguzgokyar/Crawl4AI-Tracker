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
