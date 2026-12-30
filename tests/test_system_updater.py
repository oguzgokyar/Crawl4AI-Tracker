"""Tests for low-CPU GitHub Release prebuilt bundle self-updater and supervisor overlay."""

from __future__ import annotations

import hashlib
import io
import json
import tarfile
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from crawl4ai_tracker.core.config import Settings
from crawl4ai_tracker.core.supervisor import (
    compute_deps_hash,
    read_active_state,
    resolve_active_release,
    write_active_state,
)
from crawl4ai_tracker.main import create_app
from crawl4ai_tracker.modules.system.updater import UpdateManager, _safe_extract_tar


def _make_valid_bundle(extra_files: dict[str, bytes] | None = None) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        files: dict[str, bytes] = {
            "src/crawl4ai_tracker/__init__.py": b'__version__ = "2.1.0"\n',
            "web/dist/index.html": b"<!doctype html><html><body>v2.1</body></html>",
            "pyproject.toml": b'[project]\nname = "crawl4ai-tracker"\nversion = "2.1.0"\n',
        }
        if extra_files:
            files.update(extra_files)
        for name, data in files.items():
            info = tarfile.TarInfo(name=name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


@pytest.fixture
async def update_env(tmp_path: Path):
    db_file = tmp_path / "update_test.db"
    settings = Settings(
        data_dir=tmp_path / "data",
        db_path=db_file,
        build_sha="1111111111111111111111111111111111111111",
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


async def test_update_check_apply_and_rollback_end_to_end(update_env, monkeypatch) -> None:
    client, app, tmp_path = update_env
    bundle_bytes = _make_valid_bundle()
    bundle_sha256 = hashlib.sha256(bundle_bytes).hexdigest()
    local_deps = compute_deps_hash()
    new_sha = "2222222222222222222222222222222222222222"

    manifest = {
        "version": "2.1.0",
        "sha": new_sha,
        "short_sha": new_sha[:7],
        "branch": "main",
        "built_at": "2026-12-30T21:00:00Z",
        "deps_hash": local_deps,
        "bundle_name": "crawl4ai-tracker-bundle.tar.gz",
        "bundle_sha256": bundle_sha256,
        "bundle_size": len(bundle_bytes),
        "commits": [{"sha": "2222222", "message": "feat: faster serper", "date": "2026-12-30T20:59:00Z"}],
    }

    async def fake_fetch(self: UpdateManager, asset_name: str) -> bytes:
        if asset_name == "manifest.json":
            return json.dumps(manifest).encode("utf-8")
        return bundle_bytes

    monkeypatch.setattr(UpdateManager, "_fetch_asset_bytes", fake_fetch)
    monkeypatch.delenv("SEO_SUPERVISED", raising=False)

    # 1. Check detects available update
    chk = (await client.get("/api/v1/system/update/check?force=true")).json()
    assert chk["update_available"] is True
    assert chk["current_short_sha"] == "1111111"
    assert chk["latest_short_sha"] == "2222222"
    assert chk["deps_changed"] is False
    assert chk["bundle_size"] == len(bundle_bytes)

    # 2. Apply downloads, verifies SHA256, extracts atomically, and updates active.json
    applied = await client.post("/api/v1/system/update/apply")
    assert applied.status_code == 200
    assert applied.json()["state"] == "completed"
    assert applied.json()["target_sha"] == "2222222"

    updates_dir = tmp_path / "data" / "updates"
    state = read_active_state(updates_dir)
    assert state["current"] == new_sha
    resolved_sha, resolved_dir, _ = resolve_active_release(updates_dir)
    assert resolved_sha == new_sha
    assert resolved_dir is not None and (resolved_dir / "web" / "dist" / "index.html").is_file()

    # 3. Overlay installed AFTER image build must remain active even if CI built the bundle earlier
    #    (Coolify builds the base image minutes after CI publishes the bundle for the same commit).
    still_sha, still_dir, _ = resolve_active_release(
        updates_dir, image_built_at="2026-12-30T21:05:00Z"
    )
    assert still_sha == new_sha
    assert still_dir is not None

    # Image freshness guard: a Docker image built AFTER installed_at still overrides the old overlay
    stale_sha, stale_dir, _ = resolve_active_release(
        updates_dir, image_built_at="2027-01-01T00:00:00Z"
    )
    assert stale_sha is None
    assert stale_dir is None

    # 4. Rollback clears active overlay cleanly
    rb = await client.post("/api/v1/system/update/rollback")
    assert rb.status_code == 200
    assert read_active_state(updates_dir)["current"] is None


async def test_update_guardrails_busy_scanner_deps_change_and_bad_sha(update_env, monkeypatch) -> None:
    client, app, tmp_path = update_env
    bundle_bytes = _make_valid_bundle()

    # Busy scanner blocks apply with 409 Conflict
    app.state.scanner._status.is_scanning = True
    busy_resp = await client.post("/api/v1/system/update/apply")
    assert busy_resp.status_code == 409
    app.state.scanner._status.is_scanning = False

    # Changed deps_hash blocks hot overlay with 422 ValidationError
    manifest_deps = {
        "version": "2.2.0",
        "sha": "3333333333333333333333333333333333333333",
        "short_sha": "3333333",
        "built_at": "2026-12-30T22:00:00Z",
        "deps_hash": "0000000000000000",
        "bundle_name": "crawl4ai-tracker-bundle.tar.gz",
        "bundle_sha256": hashlib.sha256(bundle_bytes).hexdigest(),
        "bundle_size": len(bundle_bytes),
    }

    async def fake_fetch_deps(self: UpdateManager, asset_name: str) -> bytes:
        return json.dumps(manifest_deps).encode("utf-8") if asset_name == "manifest.json" else bundle_bytes

    monkeypatch.setattr(UpdateManager, "_fetch_asset_bytes", fake_fetch_deps)
    deps_resp = await client.post("/api/v1/system/update/apply")
    assert deps_resp.status_code == 422

    # Corrupted SHA256 fails cleanly with 502 and leaves active.json untouched
    manifest_bad_sha = {
        **manifest_deps,
        "deps_hash": compute_deps_hash(),
        "bundle_sha256": "deadbeef" * 8,
    }

    async def fake_fetch_bad(self: UpdateManager, asset_name: str) -> bytes:
        return json.dumps(manifest_bad_sha).encode("utf-8") if asset_name == "manifest.json" else bundle_bytes

    monkeypatch.setattr(UpdateManager, "_fetch_asset_bytes", fake_fetch_bad)
    bad_resp = await client.post("/api/v1/system/update/apply")
    assert bad_resp.status_code == 502

    # Path traversal inside tarball must be rejected
    evil_bundle = _make_valid_bundle({"../escape.txt": b"boom"})
    with pytest.raises(Exception, match="geçersiz dosya yolu"):
        _safe_extract_tar(evil_bundle, tmp_path / "extract_test")

    # Active state roundtrip helper sanity
    u_dir = tmp_path / "data" / "updates"
    write_active_state(u_dir, {"current": None, "previous": None})
    assert read_active_state(u_dir)["current"] is None


async def test_update_falls_back_to_github_source_archive_when_release_missing(
    update_env, monkeypatch
) -> None:
    from crawl4ai_tracker.core.exceptions import AppError

    client, app, tmp_path = update_env
    new_sha = "4444444444444444444444444444444444444444"

    # Prepare an existing web/dist dir for the fallback to copy
    existing_web = tmp_path / "existing_web_dist"
    existing_web.mkdir(parents=True)
    (existing_web / "index.html").write_text("<html>existing-ui</html>", encoding="utf-8")
    app.state.updater.settings.web_dist_dir = existing_web

    # Build a GitHub-style repo archive (top-level folder Crawl4AI-Tracker-<sha>/)
    buf = io.BytesIO()
    prefix = f"Crawl4AI-Tracker-{new_sha}"
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, data in (
            (f"{prefix}/src/crawl4ai_tracker/__init__.py", b'__version__ = "2.3.0"\n'),
            (f"{prefix}/pyproject.toml", b'[project]\nname = "crawl4ai-tracker"\nversion = "2.3.0"\n'),
        ):
            info = tarfile.TarInfo(name=name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    source_tar_bytes = buf.getvalue()

    async def fake_404_asset(self: UpdateManager, asset_name: str) -> bytes:
        raise AppError(f"missing {asset_name}", status_code=404)

    async def fake_branch_manifest(self: UpdateManager) -> dict[str, object]:
        return {
            "version": "2.3.0",
            "sha": new_sha,
            "short_sha": new_sha[:7],
            "branch": "main",
            "built_at": "2026-12-31T01:00:00Z",
            "deps_hash": compute_deps_hash(),
            "delivery_mode": "source_archive",
            "bundle_name": "",
            "bundle_sha256": "",
            "bundle_size": 0,
            "commits": [{"sha": "4444444", "message": "feat: fallback works", "date": "2026-12-31T01:00:00Z"}],
        }

    async def fake_source_tar(self: UpdateManager, sha: str) -> bytes:
        assert sha == new_sha
        return source_tar_bytes

    monkeypatch.setattr(UpdateManager, "_fetch_asset_bytes", fake_404_asset)
    monkeypatch.setattr(UpdateManager, "_fetch_branch_fallback_manifest", fake_branch_manifest)
    monkeypatch.setattr(UpdateManager, "_fetch_source_archive_bytes", fake_source_tar)
    monkeypatch.delenv("SEO_SUPERVISED", raising=False)

    chk = (await client.get("/api/v1/system/update/check?force=true")).json()
    assert chk["error"] is None
    assert chk["update_available"] is True
    assert chk["delivery_mode"] == "source_archive"
    assert chk["latest_short_sha"] == "4444444"

    applied = await client.post("/api/v1/system/update/apply")
    assert applied.status_code == 200
    assert applied.json()["state"] == "completed"

    updates_dir = tmp_path / "data" / "updates"
    resolved_sha, resolved_dir, _ = resolve_active_release(updates_dir)
    assert resolved_sha == new_sha
    assert resolved_dir is not None
    assert (resolved_dir / "src" / "crawl4ai_tracker" / "__init__.py").is_file()
    assert (resolved_dir / "web" / "dist" / "index.html").read_text(encoding="utf-8") == "<html>existing-ui</html>"
