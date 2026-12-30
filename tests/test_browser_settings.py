"""Tests for Playwright Chromium auto-discovery, isolated profile persistence, and hot-apply API."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from crawl4ai_tracker.adapters.browser import discovery, runtime
from crawl4ai_tracker.core.config import Settings
from crawl4ai_tracker.main import create_app


@pytest.fixture
async def browser_env(tmp_path: Path, monkeypatch):
    # Preserve global runtime/env state across test isolation
    prev_env = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    prev_runtime = runtime.get_active_browser_runtime()

    db_file = tmp_path / "browser_cfg.db"
    settings = Settings(
        data_dir=tmp_path / "data",
        db_path=db_file,
        enable_scheduler=False,
    )
    app = create_app(
        settings=settings,
        database_url=f"sqlite+aiosqlite:///{db_file.as_posix()}",
        enable_scheduler=False,
    )
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            yield client, app, tmp_path

    # Restore previous runtime state cleanly
    if prev_env is None:
        os.environ.pop("PLAYWRIGHT_BROWSERS_PATH", None)
    else:
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = prev_env
    runtime.apply_browser_runtime_config(
        mode=prev_runtime.get("mode", "auto"),
        browsers_path=prev_runtime.get("browsers_path", ""),
        profile_dir=prev_runtime.get("profile_dir", ""),
        cdp_url=prev_runtime.get("cdp_url", ""),
    )


async def test_discover_prefers_compatible_shared_chromium(tmp_path: Path, monkeypatch) -> None:
    wanted = discovery.required_chromium_dir() or "chromium-1234"
    shared_dir = tmp_path / "shared_browsers"
    (shared_dir / wanted).mkdir(parents=True)

    old_dir = tmp_path / "old_browsers"
    (old_dir / "chromium-999").mkdir(parents=True)

    monkeypatch.setattr(
        discovery,
        "_candidate_browser_dirs",
        lambda extra_paths=None: [
            (str(old_dir), "container"),
            (str(shared_dir), "shared"),
        ],
    )
    report = discovery.discover_playwright_installations()
    assert report["recommended_path"] == str(shared_dir)
    by_path = {i["path"]: i for i in report["installations"]}
    assert by_path[str(shared_dir)]["compatible"] is True
    assert by_path[str(old_dir)]["compatible"] is False


async def test_browser_settings_api_save_hot_apply_and_guardrails(browser_env) -> None:
    client, app, tmp_path = browser_env
    wanted = discovery.required_chromium_dir() or "chromium-1234"
    shared_dir = tmp_path / "vps_browsers"
    (shared_dir / wanted).mkdir(parents=True)
    isolated_profile = tmp_path / "my_isolated_profile"

    # 1. Initial GET returns auto mode + isolated default profile
    init_resp = await client.get("/api/v1/system/browser")
    assert init_resp.status_code == 200
    assert init_resp.json()["mode"] == "auto"

    # 2. Save custom_path + isolated profile -> hot-applies immediately
    put_resp = await client.put(
        "/api/v1/system/browser",
        json={
            "mode": "custom_path",
            "browsers_path": str(shared_dir),
            "profile_dir": str(isolated_profile),
            "cdp_url": "",
        },
    )
    assert put_resp.status_code == 200
    body = put_resp.json()
    assert body["mode"] == "custom_path"
    assert Path(body["active_browsers_path"]).resolve() == shared_dir.resolve()
    assert Path(body["active_profile_dir"]).resolve() == isolated_profile.resolve()
    assert Path(os.environ["PLAYWRIGHT_BROWSERS_PATH"]).resolve() == shared_dir.resolve()
    assert any(
        Path(d["path"]).resolve() == shared_dir.resolve() and d["compatible"]
        for d in body["discovered"]
    )

    # 3. Validation errors: missing custom path & invalid CDP URL
    bad_dir = await client.put(
        "/api/v1/system/browser",
        json={"mode": "custom_path", "browsers_path": str(tmp_path / "does_not_exist")},
    )
    assert bad_dir.status_code == 422

    bad_cdp = await client.put(
        "/api/v1/system/browser",
        json={"mode": "cdp", "cdp_url": "ftp://invalid"},
    )
    assert bad_cdp.status_code == 422

    # 4. Valid CDP mode sets active_cdp_url
    ok_cdp = await client.put(
        "/api/v1/system/browser",
        json={"mode": "cdp", "cdp_url": "http://127.0.0.1:9222"},
    )
    assert ok_cdp.status_code == 200
    assert runtime.get_active_cdp_url() == "http://127.0.0.1:9222"

    # 5. Busy scanner blocks changes with 409 Conflict
    app.state.scanner._status.is_scanning = True
    busy = await client.put("/api/v1/system/browser", json={"mode": "auto"})
    assert busy.status_code == 409
    app.state.scanner._status.is_scanning = False


async def test_browser_settings_reports_outdated_with_upgrade_command(
    browser_env, monkeypatch
) -> None:
    client, _app, tmp_path = browser_env
    old_dir = tmp_path / "old_vps_browsers"
    (old_dir / "chromium-1100").mkdir(parents=True)

    monkeypatch.setattr(
        discovery,
        "_candidate_browser_dirs",
        lambda extra_paths=None: [(str(old_dir), "shared")],
    )
    resp = await client.get("/api/v1/system/browser")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "outdated"
    assert "chromium-1100" in data["status_message"]
    assert str(old_dir) in data["upgrade_command"]
    assert "playwright install chromium" in data["upgrade_command"]
