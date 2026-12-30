"""Low-CPU GitHub Release prebuilt bundle self-updater with atomic overlay & rollback."""

from __future__ import annotations

import asyncio
import hashlib
import io
import os
import shutil
import subprocess
import tarfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import text

from ... import __version__
from ...core.config import PROJECT_ROOT, Settings, get_settings
from ...core.database import DatabaseManager
from ...core.events import EventBus
from ...core.exceptions import AppError, ConflictError, ValidationError
from ...core.supervisor import (
    RESTART_EXIT_CODE,
    compute_deps_hash,
    is_valid_release_dir,
    read_active_state,
    read_build_meta,
    rollback_active_state,
    updates_root_dir,
    write_active_state,
)
from .schemas import UpdateCheckResponse, UpdateCommitItem, UpdateStatusResponse

_CACHE_TTL_SECONDS = 600.0


def _now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _detect_git_head() -> str:
    if not (PROJECT_ROOT / ".git").exists():
        return ""
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=str(PROJECT_ROOT),
            text=True,
            timeout=3,
            stderr=subprocess.DEVNULL,
        ).strip()
    except Exception:
        return ""


def _safe_extract_tar(archive_bytes: bytes, target_dir: Path) -> None:
    """Safely extract a gzipped tarball into target_dir blocking any path traversal."""
    target_resolved = target_dir.resolve()
    target_dir.mkdir(parents=True, exist_ok=True)

    with tarfile.open(fileobj=io.BytesIO(archive_bytes), mode="r:gz") as tf:
        members = tf.getmembers()
        for member in members:
            if member.issym() or member.islnk():
                raise AppError(
                    "Güvenlik: güncelleme paketinde sembolik bağlantı yasaktır.",
                    status_code=400,
                )
            dest = (target_resolved / member.name).resolve()
            if dest != target_resolved and target_resolved not in dest.parents:
                raise AppError(
                    "Güvenlik: güncelleme paketinde geçersiz dosya yolu.",
                    status_code=400,
                )
        tf.extractall(path=target_resolved, members=members, filter="data")


class UpdateManager:
    """Manages GitHub prebuilt bundle checks, atomic overlay installs, and hot restarts."""

    def __init__(
        self,
        *,
        db: DatabaseManager,
        events: EventBus,
        settings: Settings | None = None,
    ) -> None:
        self.db = db
        self.events = events
        self.settings = settings or get_settings()
        self._lock = asyncio.Lock()
        self._cache_manifest: dict[str, Any] | None = None
        self._cache_ts: float = 0.0
        self._status = UpdateStatusResponse()

    @property
    def updates_dir(self) -> Path:
        return updates_root_dir(self.settings)

    def get_status(self) -> UpdateStatusResponse:
        return self._status.model_copy(deep=True)

    def _current_runtime_info(self) -> tuple[str, str, str, str]:
        """Return ``(sha, short_sha, source, deps_hash)`` for the running worker."""
        overlay_sha = os.environ.get("SEO_ACTIVE_RELEASE_SHA", "").strip()
        if overlay_sha:
            return overlay_sha, overlay_sha[:7], "overlay", compute_deps_hash()

        meta = read_build_meta()
        build_sha = (self.settings.build_sha or meta.get("sha") or "").strip()
        if build_sha and build_sha != "unknown":
            return build_sha, build_sha[:7], "image", compute_deps_hash()

        git_sha = _detect_git_head()
        if git_sha:
            return git_sha, git_sha[:7], "git", compute_deps_hash()

        return "", "unknown", "base", compute_deps_hash()

    def _auth_headers(self, *, accept: str = "application/json") -> dict[str, str]:
        headers = {"Accept": accept, "User-Agent": f"Crawl4AI-Tracker/{__version__}"}
        token = self.settings.github_token.strip()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    async def _fetch_asset_bytes(self, asset_name: str) -> bytes:
        repo = self.settings.github_repo.strip()
        tag = self.settings.github_release_tag.strip() or "latest"
        token = self.settings.github_token.strip()

        async with httpx.AsyncClient(timeout=25.0, follow_redirects=True) as client:
            if token:
                rel_url = f"https://api.github.com/repos/{repo}/releases/tags/{tag}"
                rel_resp = await client.get(rel_url, headers=self._auth_headers())
                if rel_resp.status_code == 404:
                    raise AppError(
                        f"GitHub üzerinde '{tag}' sürüm paketi bulunamadı.", status_code=404
                    )
                if rel_resp.status_code != 200:
                    raise AppError(
                        f"GitHub Release okunamadı (HTTP {rel_resp.status_code}).", status_code=502
                    )
                assets = rel_resp.json().get("assets") or []
                asset = next((a for a in assets if a.get("name") == asset_name), None)
                if not asset or not asset.get("url"):
                    raise AppError(
                        f"Release içinde '{asset_name}' dosyası bulunamadı.",
                        status_code=404,
                    )
                dl = await client.get(
                    str(asset["url"]),
                    headers=self._auth_headers(accept="application/octet-stream"),
                )
            else:
                direct_url = (
                    f"https://github.com/{repo}/releases/download/{tag}/{asset_name}"
                )
                dl = await client.get(direct_url, headers=self._auth_headers(accept="*/*"))

            if dl.status_code == 404:
                raise AppError(
                    f"GitHub '{tag}' release içinde '{asset_name}' henüz yayınlanmamış.",
                    status_code=404,
                )
            if dl.status_code != 200:
                raise AppError(
                    f"GitHub indirme hatası (HTTP {dl.status_code}).", status_code=502
                )
            return dl.content

    async def _get_remote_manifest(self, *, force: bool = False) -> dict[str, Any]:
        now = time.monotonic()
        if (
            not force
            and self._cache_manifest is not None
            and (now - self._cache_ts) < _CACHE_TTL_SECONDS
        ):
            return self._cache_manifest

        raw = await self._fetch_asset_bytes("manifest.json")
        try:
            import json

            parsed = json.loads(raw.decode("utf-8"))
        except Exception as exc:
            raise AppError(f"manifest.json ayrıştırılamadı: {exc}", status_code=502) from exc
        if not isinstance(parsed, dict) or not parsed.get("sha"):
            raise AppError("manifest.json geçersiz biçimde.", status_code=502)

        self._cache_manifest = parsed
        self._cache_ts = now
        return parsed

    async def check_for_update(self, *, force: bool = False) -> UpdateCheckResponse:
        cur_sha, cur_short, source, local_deps = self._current_runtime_info()
        state = read_active_state(self.updates_dir)
        supervised = os.environ.get("SEO_SUPERVISED") == "1"
        can_rollback = bool(state.get("previous") or state.get("current"))
        repo = self.settings.github_repo.strip()
        tag = self.settings.github_release_tag.strip() or "latest"

        try:
            manifest = await self._get_remote_manifest(force=force)
        except Exception as exc:
            return UpdateCheckResponse(
                repo=repo,
                release_tag=tag,
                current_version=__version__,
                current_sha=cur_sha,
                current_short_sha=cur_short,
                runtime_source=source,
                supervised=supervised,
                can_rollback=can_rollback,
                update_available=False,
                checked_at=_now_iso(),
                error=str(exc),
            )

        remote_sha = str(manifest.get("sha") or "").strip()
        remote_short = str(manifest.get("short_sha") or remote_sha[:7]).strip()
        remote_deps = str(manifest.get("deps_hash") or "").strip()
        deps_changed = bool(local_deps and remote_deps and local_deps != remote_deps)
        update_available = bool(remote_sha and remote_sha != cur_sha)

        commits_raw = manifest.get("commits") or []
        commits = [
            UpdateCommitItem(
                sha=str(c.get("sha") or "")[:12],
                message=str(c.get("message") or ""),
                date=str(c.get("date") or ""),
            )
            for c in commits_raw
            if isinstance(c, dict)
        ]

        return UpdateCheckResponse(
            repo=repo,
            release_tag=tag,
            current_version=__version__,
            current_sha=cur_sha,
            current_short_sha=cur_short,
            runtime_source=source,
            supervised=supervised,
            can_rollback=can_rollback,
            update_available=update_available,
            latest_version=str(manifest.get("version") or __version__),
            latest_sha=remote_sha,
            latest_short_sha=remote_short,
            latest_built_at=str(manifest.get("built_at") or ""),
            bundle_size=int(manifest.get("bundle_size") or 0),
            deps_changed=deps_changed,
            commits=commits[:10],
            checked_at=_now_iso(),
            error=None,
        )

    async def _set_status(
        self,
        *,
        state: str,
        step: str,
        target_sha: str | None = None,
        error: str | None = None,
        log: str | None = None,
    ) -> None:
        self._status.state = state
        self._status.is_updating = state in ("downloading", "verifying", "extracting", "restarting")
        self._status.step = step
        if target_sha is not None:
            self._status.target_sha = target_sha
        self._status.error = error
        if log:
            self._status.logs.append(f"[{datetime.now().strftime('%H:%M:%S')}] {log}")
            self._status.logs = self._status.logs[-30:]
        await self.events.broadcast("system.update", {"status": self._status.model_dump()})

    def _prune_old_releases(self, keep_shas: set[str]) -> None:
        releases_dir = self.updates_dir / "releases"
        if not releases_dir.is_dir():
            return
        for child in releases_dir.iterdir():
            if child.is_dir() and child.name not in keep_shas:
                shutil.rmtree(child, ignore_errors=True)

    async def _flush_sqlite_wal(self) -> None:
        try:
            async with self.db.engine.begin() as conn:
                await conn.execute(text("PRAGMA wal_checkpoint(TRUNCATE);"))
        except Exception:
            pass

    def _schedule_supervised_restart(self) -> None:
        async def _exit_soon() -> None:
            await asyncio.sleep(0.6)
            os._exit(RESTART_EXIT_CODE)

        asyncio.create_task(_exit_soon())

    async def apply_update(self, *, scanner_busy: bool) -> UpdateStatusResponse:
        if scanner_busy:
            raise ConflictError(
                "Aktif tarama veya CAPTCHA beklemesi sürerken güncelleme yapılamaz."
            )
        if self._lock.locked():
            raise ConflictError("Zaten devam eden bir güncelleme işlemi var.")

        async with self._lock:
            self._status = UpdateStatusResponse(state="downloading", is_updating=True, logs=[])
            try:
                await self._set_status(
                    state="downloading",
                    step="GitHub manifest kontrol ediliyor...",
                    log="GitHub Release manifest.json indiriliyor.",
                )
                manifest = await self._get_remote_manifest(force=True)
                cur_sha, _, _, local_deps = self._current_runtime_info()
                remote_sha = str(manifest.get("sha") or "").strip()
                remote_short = str(manifest.get("short_sha") or remote_sha[:7]).strip()
                remote_deps = str(manifest.get("deps_hash") or "").strip()

                if not remote_sha:
                    raise AppError("Geçersiz manifest: sha alanı boş.", status_code=502)
                if remote_sha == cur_sha:
                    await self._set_status(
                        state="idle",
                        step="Uygulama zaten güncel.",
                        target_sha=remote_short,
                        log=f"Mevcut sürüm ({remote_short}) zaten en güncel sürüm.",
                    )
                    return self.get_status()

                if local_deps and remote_deps and local_deps != remote_deps:
                    raise ValidationError(
                        "Bu sürümde yeni Python/Playwright bağımlılıkları eklendiği için "
                        "tek seferlik konteyner/ortam güncellemesi (Coolify Redeploy veya uv sync) gerekir."
                    )

                bundle_name = str(manifest.get("bundle_name") or "crawl4ai-tracker-bundle.tar.gz")
                expected_sha256 = str(manifest.get("bundle_sha256") or "").strip().lower()
                if not expected_sha256:
                    raise AppError("manifest.json içinde bundle_sha256 eksik.", status_code=502)

                await self._set_status(
                    state="downloading",
                    step=f"Paket indiriliyor ({remote_short})...",
                    target_sha=remote_short,
                    log=f"{bundle_name} indiriliyor...",
                )
                archive_bytes = await self._fetch_asset_bytes(bundle_name)

                await self._set_status(
                    state="verifying",
                    step="SHA256 bütünlüğü doğrulanıyor...",
                    log=f"{len(archive_bytes) // 1024} KB indirildi, SHA256 kontrol ediliyor.",
                )
                actual_sha256 = hashlib.sha256(archive_bytes).hexdigest().lower()
                if actual_sha256 != expected_sha256:
                    raise AppError(
                        "İndirilen güncelleme paketinin SHA256 imzası uyuşmuyor.",
                        status_code=502,
                    )

                await self._set_status(
                    state="extracting",
                    step="Yeni sürüm atomik olarak açılıyor...",
                    log=f"releases/{remote_short} dizinine açılıyor.",
                )
                releases_dir = self.updates_dir / "releases"
                staging_dir = releases_dir / f".tmp-{remote_sha}"
                final_dir = releases_dir / remote_sha
                if staging_dir.exists():
                    shutil.rmtree(staging_dir, ignore_errors=True)
                await asyncio.to_thread(_safe_extract_tar, archive_bytes, staging_dir)

                if not is_valid_release_dir(staging_dir):
                    shutil.rmtree(staging_dir, ignore_errors=True)
                    raise AppError(
                        "Güncelleme paketi eksik (src veya web/dist bulunamadı).",
                        status_code=502,
                    )

                if final_dir.exists():
                    shutil.rmtree(final_dir, ignore_errors=True)
                os.replace(staging_dir, final_dir)

                prev_state = read_active_state(self.updates_dir)
                prev_current = str(prev_state.get("current") or "").strip() or None
                prev_built = str(prev_state.get("current_built_at") or "").strip()
                new_built = str(manifest.get("built_at") or _now_iso())

                await self._flush_sqlite_wal()
                write_active_state(
                    self.updates_dir,
                    {
                        "current": remote_sha,
                        "current_built_at": new_built,
                        "previous": prev_current if prev_current != remote_sha else None,
                        "previous_built_at": prev_built if prev_current != remote_sha else "",
                    },
                )
                keep = {remote_sha}
                if prev_current:
                    keep.add(prev_current)
                self._prune_old_releases(keep)

                supervised = os.environ.get("SEO_SUPERVISED") == "1"
                if supervised:
                    await self._set_status(
                        state="restarting",
                        step=f"Worker yenileniyor ({remote_short}) — konteyner kapanmaz...",
                        target_sha=remote_short,
                        log="SQLite WAL yazıldı, worker 1-2 saniye içinde yeni sürümle açılacak.",
                    )
                    self._schedule_supervised_restart()
                else:
                    await self._set_status(
                        state="completed",
                        step=f"Sürüm {remote_short} indirildi. Etkinleşmesi için uygulamayı yeniden başlatın.",
                        target_sha=remote_short,
                        log="Gözetimsiz (unsupervised) modda çalışılıyor; manuel restart gerekiyor.",
                    )
                return self.get_status()
            except Exception as exc:
                await self._set_status(
                    state="error",
                    step="Güncelleme başarısız oldu.",
                    error=str(exc),
                    log=f"Hata: {exc}",
                )
                raise

    async def rollback(self, *, scanner_busy: bool) -> UpdateStatusResponse:
        if scanner_busy:
            raise ConflictError("Aktif tarama sürerken geri alma yapılamaz.")
        if self._lock.locked():
            raise ConflictError("Devam eden güncelleme işlemi var.")

        async with self._lock:
            state = read_active_state(self.updates_dir)
            if not state.get("current") and not state.get("previous"):
                raise ValidationError("Geri dönülecek önceki bir güncelleme kaydı bulunamadı.")

            await self._flush_sqlite_wal()
            rolled_sha = rollback_active_state(self.updates_dir)
            label = rolled_sha[:7] if rolled_sha else "base"
            supervised = os.environ.get("SEO_SUPERVISED") == "1"
            await self._set_status(
                state="restarting" if supervised else "completed",
                step=f"Önceki sürüme ({label}) dönülüyor...",
                target_sha=label,
                log=f"Rollback tamamlandı → {label}",
            )
            if supervised:
                self._schedule_supervised_restart()
            return self.get_status()
