"""Google session health checker for CAPTCHA detection and recovery."""

from __future__ import annotations

import asyncio
import json
import os
import time
from typing import Any

from .runtime import (
    DATA_DIR,
    SEO,
    build_google_browser_spec,
    ensure_cdp_chrome,
    is_captcha_browser_open,
    is_server_mode,
)

STATE_FILE = os.path.join(DATA_DIR, "google_session_state.json")

CAPTCHA_SIGNALS = [
    "solvesimplechallenge",
    "recaptcha__tr.js",
    "detected unusual traffic",
    "our systems have detected unusual traffic",
    "sistemlerimiz alışılmadık bir trafik",
    "robot olmadığını kanıtla",
    "captcha-form",
]


class GoogleSessionChecker:
    def __init__(self) -> None:
        self._state = self._load_state()

    def _load_state(self) -> dict[str, Any]:
        if os.path.exists(STATE_FILE):
            try:
                with open(STATE_FILE, encoding="utf-8") as fh:
                    return json.load(fh)
            except Exception:
                pass
        return {"blocked": False, "last_check": 0, "last_error": None}

    def _save_state(self) -> None:
        try:
            os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
            with open(STATE_FILE, "w", encoding="utf-8") as fh:
                json.dump(self._state, fh)
        except Exception:
            pass

    @property
    def state(self) -> dict[str, Any]:
        self._state = self._load_state()
        return dict(self._state)

    def mark_resolved(self) -> None:
        self._state["blocked"] = False
        self._state["last_error"] = None
        self._state["resolved_at"] = time.time()
        self._save_state()

    def mark_blocked(self, reason: str = "captcha") -> None:
        self._state["blocked"] = True
        self._state["healthy_verified"] = False
        self._state["last_error"] = reason
        self._state["blocked_at"] = time.time()
        self._save_state()

    async def is_healthy(
        self,
        force_check: bool = False,
        test_url: str | None = None,
        language: str = "tr",
    ) -> bool:
        now = time.time()
        self._state = self._load_state()
        if self._state.get("blocked") and not force_check:
            return False
        if not force_check and now - self._state.get("last_check", 0) < 300:
            return bool(self._state.get("healthy_verified", False))

        result = await self._do_health_check(test_url=test_url, language=language)
        self._state["last_check"] = now
        self._save_state()
        return result

    async def _do_health_check(
        self, test_url: str | None = None, language: str = "tr"
    ) -> bool:
        target_url = test_url or "https://www.google.com/search?q=seo+test&hl=tr&gl=tr"
        if not is_server_mode() and is_captcha_browser_open():
            self._state["healthy_verified"] = False
            self._state["last_error"] = "captcha_browser_still_open"
            return False

        try:
            from playwright.async_api import async_playwright

            if is_server_mode():
                if not await asyncio.to_thread(ensure_cdp_chrome):
                    self._state["healthy_verified"] = False
                    self._state["last_error"] = "cdp_unavailable"
                    return False
                async with async_playwright() as p:
                    browser = await p.chromium.connect_over_cdp(SEO.url, timeout=3000)
                    if not browser.contexts:
                        return False
                    page = await browser.contexts[0].new_page()
                    try:
                        return await self._verify_google_page(page, target_url)
                    finally:
                        await page.close()

            os.makedirs(SEO.profile, exist_ok=True)
            spec = build_google_browser_spec("desktop", language)
            last_exc: Exception | None = None
            for attempt in range(3):
                try:
                    async with async_playwright() as p:
                        context = await p.chromium.launch_persistent_context(
                            SEO.profile,
                            headless=True,
                            user_agent=spec["user_agent"],
                            viewport=spec["viewport"],
                            locale=spec["locale"],
                            extra_http_headers={"Accept-Language": spec["accept_language"]},
                            args=spec["args"],
                        )
                        try:
                            page = await context.new_page()
                            return await self._verify_google_page(page, target_url)
                        finally:
                            await context.close()
                except Exception as exc:
                    last_exc = exc
                    if attempt < 2:
                        await asyncio.sleep(0.6)
            self._state["healthy_verified"] = False
            self._state["last_error"] = f"profile_locked_or_launch_failed:{last_exc}"
            return False
        except Exception as exc:
            self._state["healthy_verified"] = False
            self._state["last_error"] = f"health_check_failed:{exc}"
            return False

    async def _verify_google_page(self, page: Any, target_url: str) -> bool:
        response = await page.goto(target_url, wait_until="domcontentloaded", timeout=15000)
        current_url = (page.url or "").lower()
        html = (await page.content()).lower()

        if "consent.google." in current_url:
            self._state["healthy_verified"] = False
            self._state["last_error"] = "google_consent_required"
            return False

        has_serp = bool(await page.locator("#search, #rso, div.tF2Cxc, div.yuRUbf").count())
        blocked = (
            response is None
            or response.status in (403, 429)
            or "/sorry/" in current_url
            or (not has_serp and any(signal in html for signal in CAPTCHA_SIGNALS))
        )
        if blocked:
            self.mark_blocked("captcha_or_http_block")
            return False
        if not has_serp:
            self._state["healthy_verified"] = False
            self._state["last_error"] = "serp_unverified"
            return False
        self._state["healthy_verified"] = True
        self.mark_resolved()
        return True
