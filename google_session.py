"""
Google Session Health Checker
-------------------------------
Tarama öncesi Google'ın CAPTCHA/bot engeli koyup koymadığını test eder.
Sonuç shared state dosyasına yazılır: /tmp/google_session_state.json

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

STATE_FILE = "/tmp/google_session_state.json"
CHROME_PROFILE_SEO = "/opt/data/chrome_profile_seo"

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
        import sys, importlib
        for mod_name in ['browser_job_coordinator', 'seo_rank_tracker.tracker', 'seo_rank_tracker.engines.google', 'crawl4ai.browser_manager', 'crawl4ai.async_webcrawler']:
            if mod_name in sys.modules:
                try:
                    importlib.reload(sys.modules[mod_name])
                    print(f"[HotReload] Reloaded {mod_name} successfully in PID {os.getpid()}")
                except Exception as e:
                    print(f"[HotReload Error] {mod_name}: {e}")
        self._state = self._load_state()

    def _load_state(self) -> Dict:
        if os.path.exists(STATE_FILE):
            try:
                with open(STATE_FILE) as f:
                    return json.load(f)
            except Exception:
                pass
        return {"blocked": False, "last_check": 0, "last_error": None}

    def _save_state(self):
        try:
            with open(STATE_FILE, "w") as f:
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

    async def is_healthy(self, force_check: bool = False) -> bool:
        """
        Google oturumunun sağlıklı olup olmadığını kontrol eder.
        Profilde/Cache'de geçerli çerezler varsa her zaman sağlıklı döner.
        """
        now = time.time()

        # Cached cookies cannot prove CAPTCHA resolution. Block until explicit,
        # live verification requested by the user.
        self._state = self._load_state()
        if self._state.get('blocked') and not force_check:
            return False
        if not force_check and now - self._state.get('last_check', 0) < 300:
            return self._state.get('healthy_verified', False)

        result = await self._do_health_check()
        self._state["last_check"] = now
        self._save_state()
        return result

    async def _do_health_check(self) -> bool:
        """Inspect the same isolated SEO browser; never spawn a second crawler."""
        try:
            from .cdp_browser import CDP_URL, ensure_cdp_chrome
            from playwright.async_api import async_playwright
            if not await asyncio.to_thread(ensure_cdp_chrome):
                self._state['healthy_verified'] = False
                self._state['last_error'] = 'cdp_unavailable'
                return False
            async with async_playwright() as p:
                browser = await p.chromium.connect_over_cdp(CDP_URL, timeout=3000)
                if not browser.contexts:
                    return False
                context = browser.contexts[0]
                # A temporary owned page only; no user tab navigation/closure.
                page = await context.new_page()
                try:
                    response = await page.goto('https://www.google.com/search?q=seo+test', wait_until='domcontentloaded', timeout=15000)
                    html = (await page.content()).lower()
                    blocked = (response is None or response.status in (403, 429) or '/sorry/' in page.url or any(signal in html for signal in CAPTCHA_SIGNALS))
                    if blocked:
                        self.mark_blocked('captcha_or_http_block')
                        return False
                    # Positive SERP marker, not merely absence of a challenge.
                    if not await page.locator('#search, #rso').count():
                        self._state['healthy_verified'] = False
                        self._state['last_error'] = 'serp_unverified'
                        return False
                finally:
                    await page.close()
            self._state['healthy_verified'] = True
            self.mark_resolved()
            return True
        except Exception as exc:
            self._state['healthy_verified'] = False
            self._state['last_error'] = f'health_check_failed:{exc}'
            return False
