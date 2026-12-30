"""Persistent browser runtime configuration, auto-discovery, and isolated live probe."""

from __future__ import annotations

import importlib.metadata as md
import os
import time
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from ...adapters.browser.discovery import discover_playwright_installations
from ...adapters.browser.runtime import (
    SEO,
    apply_browser_runtime_config,
    default_profile_dir,
    get_active_browser_runtime,
    is_captcha_browser_open,
)
from ...core.config import get_settings
from ...core.exceptions import ConflictError, ValidationError
from ...core.models import BrowserRuntimeConfig
from .schemas import (
    BrowserSettingsOut,
    BrowserSettingsUpdate,
    BrowserTestResponse,
    DiscoveredBrowserItem,
)

VALID_BROWSER_MODES = ("auto", "custom_path", "cdp")


def _now_str() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")


async def _get_or_default_row(session: AsyncSession) -> BrowserRuntimeConfig | None:
    return await session.get(BrowserRuntimeConfig, 1)


async def sync_browser_runtime_from_db(session: AsyncSession) -> dict[str, str]:
    """Load persisted browser preferences from SQLite on startup and hot-apply them."""
    cfg = get_settings()
    row = await _get_or_default_row(session)
    if row is not None:
        return apply_browser_runtime_config(
            mode=row.mode,
            browsers_path=row.browsers_path,
            profile_dir=row.profile_dir,
            cdp_url=row.cdp_url,
        )
    env_cdp = cfg.browser_cdp_url.strip()
    return apply_browser_runtime_config(
        mode="cdp" if env_cdp else "auto",
        browsers_path="",
        profile_dir=cfg.browser_profile_dir.strip(),
        cdp_url=env_cdp,
    )


async def get_browser_settings(session: AsyncSession) -> BrowserSettingsOut:
    row = await _get_or_default_row(session)
    mode = row.mode if row else ("cdp" if get_settings().browser_cdp_url.strip() else "auto")
    saved_browsers_path = row.browsers_path if row else ""
    saved_profile_dir = row.profile_dir if row else get_settings().browser_profile_dir.strip()
    saved_cdp_url = row.cdp_url if row else get_settings().browser_cdp_url.strip()
    updated_at = row.updated_at if row else None

    active = get_active_browser_runtime()
    extra = [p for p in (saved_browsers_path, active.get("browsers_path", "")) if p]
    disc = discover_playwright_installations(extra_paths=extra)

    items = [
        DiscoveredBrowserItem(
            path=str(it["path"]),
            source=str(it["source"]),
            revisions=[str(r) for r in it["revisions"]],
            compatible=bool(it["compatible"]),
            read_only=bool(it["read_only"]),
        )
        for it in disc["installations"]
    ]
    try:
        pw_ver = md.version("playwright")
    except md.PackageNotFoundError:
        pw_ver = "1.62.0"

    required_rev = str(disc["required_revision"])
    recommended = disc.get("recommended_path")

    if mode == "cdp" and saved_cdp_url:
        status = "ok"
        status_message = f"Harici CDP tarayıcı aktif ({saved_cdp_url})."
        upgrade_command = ""
    elif recommended:
        status = "ok"
        status_message = f"Uyumlu Chromium aktif ({required_rev})."
        upgrade_command = ""
    elif items:
        first = items[0]
        found_str = ", ".join(first.revisions[:3])
        status = "outdated"
        status_message = (
            f"Sunucudaki Chromium sürümü eski (bulunan: {found_str}, beklenen: {required_rev}). "
            "Paralel kopya kurulmadı; sunucuda mevcut dizini yükseltin."
        )
        upgrade_command = (
            f"PLAYWRIGHT_BROWSERS_PATH={first.path} "
            f"uvx --from playwright=={pw_ver} playwright install chromium"
        )
    else:
        status = "missing"
        status_message = (
            f"Uyumlu Playwright Chromium ({required_rev}) bulunamadı. "
            "Paralel kurulum yapılmadı; VPS tarayıcı dizinini bağlayın veya sunucuda kurun."
        )
        target_dir = saved_browsers_path or "/opt/data/browsers"
        upgrade_command = (
            f"PLAYWRIGHT_BROWSERS_PATH={target_dir} "
            f"uvx --from playwright=={pw_ver} playwright install chromium"
        )

    return BrowserSettingsOut(
        mode=mode,
        browsers_path=saved_browsers_path,
        profile_dir=saved_profile_dir,
        cdp_url=saved_cdp_url,
        default_profile_dir=default_profile_dir(),
        active_browsers_path=active.get("browsers_path", ""),
        active_profile_dir=active.get("profile_dir", default_profile_dir()),
        active_cdp_url=active.get("cdp_url", ""),
        active_source=active.get("source", "auto"),
        required_revision=required_rev,
        playwright_version=pw_ver,
        status=status,
        status_message=status_message,
        upgrade_command=upgrade_command,
        recommended_path=recommended,
        discovered=items,
        updated_at=updated_at,
    )


async def save_browser_settings(
    session: AsyncSession, body: BrowserSettingsUpdate, *, scanner_busy: bool = False
) -> BrowserSettingsOut:
    if scanner_busy:
        raise ConflictError(
            "Aktif tarama devam ederken tarayıcı yapılandırması değiştirilemez."
        )

    mode = body.mode.strip().lower()
    if mode not in VALID_BROWSER_MODES:
        raise ValidationError(
            f"Geçersiz tarayıcı modu: {mode}. Geçerli değerler: {', '.join(VALID_BROWSER_MODES)}."
        )

    browsers_path = body.browsers_path.strip()
    profile_dir = body.profile_dir.strip()
    cdp_url = body.cdp_url.strip()

    if mode == "custom_path":
        if not browsers_path:
            raise ValidationError("Özel Playwright dizini modu için yol zorunludur.")
        expanded = os.path.abspath(os.path.expanduser(browsers_path))
        if not os.path.isdir(expanded):
            raise ValidationError(f"Belirtilen Playwright dizini bulunamadı: {expanded}")
        browsers_path = expanded
    elif mode == "cdp" and not cdp_url.startswith(("http://", "https://", "ws://", "wss://")):
        raise ValidationError(
            "CDP URL 'http://', 'https://', 'ws://' veya 'wss://' ile başlamalıdır."
        )

    if profile_dir:
        profile_dir = os.path.abspath(os.path.expanduser(profile_dir))

    row = await _get_or_default_row(session)
    if row is None:
        row = BrowserRuntimeConfig(id=1)
        session.add(row)

    row.mode = mode
    row.browsers_path = browsers_path
    row.profile_dir = profile_dir
    row.cdp_url = cdp_url
    row.updated_at = _now_str()
    await session.commit()

    apply_browser_runtime_config(
        mode=mode,
        browsers_path=browsers_path,
        profile_dir=profile_dir,
        cdp_url=cdp_url,
    )
    return await get_browser_settings(session)


async def test_browser_runtime(
    session: AsyncSession, *, scanner_busy: bool = False
) -> BrowserTestResponse:
    """Launch & close an isolated headless Chromium check without affecting other VPS tasks."""
    if scanner_busy:
        raise ConflictError("Aktif tarama sürerken tarayıcı testi çalıştırılamaz.")
    if is_captcha_browser_open():
        raise ConflictError("Yerel CAPTCHA doğrulama penceresi açıkken test yapılamaz.")

    active = get_active_browser_runtime()
    mode = active.get("mode", "auto")
    started = time.monotonic()

    try:
        from playwright.async_api import async_playwright

        async with async_playwright() as p:
            if mode == "cdp" and active.get("cdp_url"):
                browser = await p.chromium.connect_over_cdp(active["cdp_url"], timeout=10_000)
                ver = browser.version
                ctx = await browser.new_context()
                page = await ctx.new_page()
                await page.set_content("<html><body>ok</body></html>")
                await ctx.close()
                await browser.close()
                ms = int((time.monotonic() - started) * 1000)
                return BrowserTestResponse(
                    success=True,
                    mode=mode,
                    browser_version=ver,
                    browsers_path=active.get("cdp_url", ""),
                    profile_dir=active.get("profile_dir", ""),
                    duration_ms=ms,
                    message=f"Harici CDP bağlantısı başarılı (Chromium {ver}, izole context, {ms} ms).",
                )

            profile_path = active.get("profile_dir") or default_profile_dir()
            os.makedirs(profile_path, exist_ok=True)
            with SEO.job():
                ctx = await p.chromium.launch_persistent_context(
                    profile_path,
                    headless=True,
                    args=["--no-sandbox", "--disable-dev-shm-usage"],
                    timeout=15_000,
                )
                ver = ctx.browser.version if ctx.browser else "chromium"
                page = await ctx.new_page()
                await page.set_content("<html><body>ok</body></html>")
                await page.close()
                await ctx.close()

            ms = int((time.monotonic() - started) * 1000)
            return BrowserTestResponse(
                success=True,
                mode=mode,
                browser_version=ver,
                browsers_path=active.get("browsers_path", ""),
                profile_dir=profile_path,
                duration_ms=ms,
                message=(
                    f"İzole profil ile Chromium {ver} başarıyla açılıp kapandı ({ms} ms)."
                ),
            )
    except Exception as exc:
        ms = int((time.monotonic() - started) * 1000)
        return BrowserTestResponse(
            success=False,
            mode=mode,
            browser_version="",
            browsers_path=active.get("browsers_path") or active.get("cdp_url", ""),
            profile_dir=active.get("profile_dir", ""),
            duration_ms=ms,
            message=f"Tarayıcı testi başarısız: {exc}",
        )
