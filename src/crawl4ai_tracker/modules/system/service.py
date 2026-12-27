"""System metadata & quick doctor diagnostics."""

from __future__ import annotations

import importlib.metadata as md
import os
import platform
import sys

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ... import __version__
from ...adapters.browser.runtime import MODE as BROWSER_MODE
from ...adapters.browser.runtime import SEO as SEO_RUNTIME
from ...adapters.browser.runtime import is_server_mode, required_chromium_dir
from ...adapters.engines import list_registered_engines
from ...core.config import DEVICE_PROFILES, LANGUAGES, LOCATIONS, SEARCH_TYPES, get_settings
from .schemas import HealthCheckItem, SystemHealthResponse, SystemMetaResponse


def get_system_meta() -> SystemMetaResponse:
    settings = get_settings()
    return SystemMetaResponse(
        version=__version__,
        browser_mode=BROWSER_MODE,
        scheduler_active=settings.enable_scheduler,
        novnc_url=settings.novnc_url if is_server_mode() else "",
        engines=list_registered_engines(),
        devices=[{"id": k, "name": v["name"]} for k, v in DEVICE_PROFILES.items()],
        locations=[{"id": k, "name": v["name"], "default_lang": v["default_lang"]} for k, v in LOCATIONS.items()],
        languages=[{"id": k, "name": v["name"]} for k, v in LANGUAGES.items()],
        search_types=list(SEARCH_TYPES.values()),
    )


def _resolve_chromium_path() -> str:
    base = os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or {
        "Windows": os.path.join(os.environ.get("LOCALAPPDATA", ""), "ms-playwright"),
        "Darwin": os.path.expanduser("~/Library/Caches/ms-playwright"),
    }.get(platform.system(), os.path.expanduser("~/.cache/ms-playwright"))
    build = required_chromium_dir() or "chromium"
    return os.path.join(base, build)


async def get_system_health(session: AsyncSession, active_ws: int) -> SystemHealthResponse:
    settings = get_settings()
    checks: list[HealthCheckItem] = []

    for dist in ("fastapi", "sqlalchemy", "crawl4ai", "playwright", "beautifulsoup4"):
        try:
            ver = md.version(dist)
            checks.append(HealthCheckItem(name=f"Paket: {dist}", ok=True, detail=f"v{ver}"))
        except md.PackageNotFoundError:
            checks.append(HealthCheckItem(name=f"Paket: {dist}", ok=False, detail="Kurulu değil"))

    chromium_path = _resolve_chromium_path()
    checks.append(
        HealthCheckItem(
            name="Playwright Chromium",
            ok=os.path.exists(chromium_path),
            detail=chromium_path if os.path.exists(chromium_path) else f"Bulunamadı ({chromium_path})",
        )
    )

    try:
        mode = (await session.execute(text("PRAGMA journal_mode;"))).scalar()
        checks.append(HealthCheckItem(name="SQLite Veritabanı", ok=True, detail=f"Aktif (journal_mode={mode})"))
    except Exception as exc:
        checks.append(HealthCheckItem(name="SQLite Veritabanı", ok=False, detail=str(exc)))

    return SystemHealthResponse(
        healthy=all(c.ok for c in checks),
        python_version=sys.version.split()[0],
        browser_mode=BROWSER_MODE,
        profile_dir=str(SEO_RUNTIME.profile),
        db_path=str(settings.resolved_db_path()),
        active_ws_clients=active_ws,
        checks=checks,
    )
