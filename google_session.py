"""
Google Session Health Checker
-------------------------------
Tarama öncesi Google'ın CAPTCHA/bot engeli koyup koymadığını kontrol eder.
Sonuç platform bağımsız durum dosyasına yazılır: <SEO_DATA_DIR>/google_session_state.json

Kullanım:
    from seo_rank_tracker.google_session import GoogleSessionChecker
    checker = GoogleSessionChecker()
    ok = await checker.is_healthy()
"""

import asyncio
import json
import os
import time
from typing import Dict

from .browser_runtime import DATA_DIR as _DATA_DIR, SEO as _SEO_RUNTIME, is_server_mode

STATE_FILE = os.path.join(_DATA_DIR, "google_session_state.json")
CHROME_PROFILE_SEO = _SEO_RUNTIME.profile

# CAPTCHA tespit desenleri (yalnızca gerçek bot engeli sayfalarında bulunan kesin sinyaller)
CAPTCHA_SIGNALS = [
    "solvesimplechallenge",
    "recaptcha__tr.js",
    "detected unusual traffic",
    "our systems have detected unusual traffic",
    "sistemlerimiz alışılmadık bir trafik",
    "robot olmadığını kanıtla"
]

class GoogleSessionChecker:
    def __init__(self):
        self._state = self._load_state()

    def _load_state(self) -> Dict:
        if os.path.exists(STATE_FILE):
            try:
                with open(STATE_FILE, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {"blocked": False, "last_check": 0, "last_error": None}

    def _save_state(self):
        try:
            os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
            with open(STATE_FILE, "w", encoding="utf-8") as f:
                json.dump(self._state, f)
        except Exception:
            pass

    def is_blocked(self) -> bool:
        """Anlık durum — health check yapmadan önbelleği kontrol eder."""
        return self._state.get("blocked", False)

    def mark_resolved(self):
        """Kullanıcı CAPTCHA'yı çözdükten sonra çağrılır."""
        self._state["blocked"] = False
        self._state["last_error"] = None
        self._state["resolved_at"] = time.time()
        self._save_state()
        print("[GoogleSession] ✅ CAPTCHA çözüldü, oturum sağlıklı olarak işaretlendi.")

    def mark_blocked(self, reason: str = "captcha"):
        self._state["blocked"] = True
        self._state["healthy_verified"] = False
        self._state["last_error"] = reason
        self._state["blocked_at"] = time.time()
        self._save_state()

    async def is_healthy(self, force_check: bool = False, test_url: str = None) -> bool:
        """
        Google oturumunun sağlıklı olup olmadığını kontrol eder.
        """
        now = time.time()

        # Cached cookies cannot prove CAPTCHA resolution. Block until explicit,
        # live verification requested by the user.
        self._state = self._load_state()
        if self._state.get('blocked') and not force_check:
            return False
        if not force_check and now - self._state.get('last_check', 0) < 300:
            return self._state.get('healthy_verified', False)

        result = await self._do_health_check(test_url=test_url)
        self._state["last_check"] = now
        self._save_state()
        return result

    async def _do_health_check(self, test_url: str = None) -> bool:
        """Sunucu modunda paylaşılan CDP oturumunu, gömülü modda yerel persistent profili doğrular."""
        target_url = test_url or 'https://www.google.com/search?q=seo+test&hl=tr&gl=tr'
        try:
            from playwright.async_api import async_playwright
            if is_server_mode():
                from .cdp_browser import CDP_URL, ensure_cdp_chrome
                if not await asyncio.to_thread(ensure_cdp_chrome):
                    self._state['healthy_verified'] = False
                    self._state['last_error'] = 'cdp_unavailable'
                    return False
                async with async_playwright() as p:
                    browser = await p.chromium.connect_over_cdp(CDP_URL, timeout=3000)
                    if not browser.contexts:
                        return False
                    context = browser.contexts[0]
                    page = await context.new_page()
                    try:
                        return await self._verify_google_page(page, target_url)
                    finally:
                        await page.close()
            else:
                os.makedirs(CHROME_PROFILE_SEO, exist_ok=True)
                async with async_playwright() as p:
                    context = await p.chromium.launch_persistent_context(
                        CHROME_PROFILE_SEO,
                        headless=True,
                        args=[
                            "--no-sandbox",
                            "--disable-dev-shm-usage",
                            "--disable-blink-features=AutomationControlled",
                        ]
                    )
                    try:
                        page = await context.new_page()
                        return await self._verify_google_page(page, target_url)
                    finally:
                        await context.close()
        except Exception as exc:
            self._state['healthy_verified'] = False
            self._state['last_error'] = f'health_check_failed:{exc}'
            return False

    async def _verify_google_page(self, page, target_url: str = 'https://www.google.com/search?q=seo+test&hl=tr&gl=tr') -> bool:
        response = await page.goto(target_url, wait_until='domcontentloaded', timeout=15000)
        html = (await page.content()).lower()
        blocked = (
            response is None
            or response.status in (403, 429)
            or '/sorry/' in page.url
            or any(signal in html for signal in CAPTCHA_SIGNALS)
        )
        if blocked:
            self.mark_blocked('captcha_or_http_block')
            return False
        if not await page.locator('#search, #rso').count():
            self._state['healthy_verified'] = False
            self._state['last_error'] = 'serp_unverified'
            return False
        self._state['healthy_verified'] = True
        self.mark_resolved()
        return True
