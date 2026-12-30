"""System metadata & quick doctor diagnostics."""

from __future__ import annotations

import importlib.metadata as md
import sys

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ... import __version__
from ...adapters.browser.discovery import discover_playwright_installations
from ...adapters.browser.runtime import MODE as BROWSER_MODE
from ...adapters.browser.runtime import (
    get_active_browser_runtime,
    is_server_mode,
)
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


async def get_system_health(session: AsyncSession, active_ws: int) -> SystemHealthResponse:
    settings = get_settings()
    checks: list[HealthCheckItem] = []

    for dist in ("fastapi", "sqlalchemy", "crawl4ai", "playwright", "beautifulsoup4"):
        try:
            ver = md.version(dist)
            checks.append(HealthCheckItem(name=f"Paket: {dist}", ok=True, detail=f"v{ver}"))
        except md.PackageNotFoundError:
            checks.append(HealthCheckItem(name=f"Paket: {dist}", ok=False, detail="Kurulu değil"))

    active_browser = get_active_browser_runtime()
    if active_browser.get("mode") == "cdp" and active_browser.get("cdp_url"):
        checks.append(
            HealthCheckItem(
                name="Playwright Chromium",
                ok=True,
                detail=f"Harici CDP ({active_browser['cdp_url']})",
            )
        )
    else:
        extra = [active_browser["browsers_path"]] if active_browser.get("browsers_path") else None
        disc = discover_playwright_installations(extra_paths=extra)
        rec = disc.get("recommended_path")
        wanted = disc.get("required_revision", "chromium")
        if rec:
            matched = next((i for i in disc["installations"] if i["path"] == rec), None)
            ro_tag = " [salt-okunur]" if matched and matched.get("read_only") else ""
            checks.append(
                HealthCheckItem(
                    name="Playwright Chromium",
                    ok=True,
                    detail=f"{rec} ({wanted}){ro_tag}",
                )
            )
        elif disc["installations"]:
            found_revs = ", ".join(disc["installations"][0]["revisions"][:2])
            checks.append(
                HealthCheckItem(
                    name="Playwright Chromium",
                    ok=False,
                    detail=f"Sürüm uyumsuz: {wanted} bekleniyor, bulunan: {found_revs}",
                )
            )
        else:
            checks.append(
                HealthCheckItem(
                    name="Playwright Chromium",
                    ok=False,
                    detail=f"Bulunamadı ({wanted} bekleniyor)",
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
        browser_mode=active_browser.get("mode") or BROWSER_MODE,
        profile_dir=active_browser.get("profile_dir", ""),
        db_path=str(settings.resolved_db_path()),
        active_ws_clients=active_ws,
        checks=checks,
    )
