"""SEO-only CDP browser: 9223, persistent SEO profile; no shared desktop kills.

In embedded mode (no shared browser_lifecycle on the host) there is no CDP/noVNC
browser; these helpers report "unavailable" instead of crashing.
"""
import asyncio
from urllib.parse import urlparse
from .browser_runtime import SEO, is_server_mode
PROFILE_DIR = SEO.profile
CDP_URL = SEO.url
VNC_PORT = SEO.vnc_port

def is_cdp_available():
    return is_server_mode() and SEO.available() and SEO.owned_alive(SEO.read())

def ensure_cdp_chrome(target_url=None, interactive=True):
    if not is_server_mode():
        return False
    ok = SEO.start(target_url or 'https://www.google.com', interactive=interactive)
    if ok:
        SEO.schedule_idle_cleanup(900)
    return ok

def cleanup_idle(idle_seconds=900):
    return SEO.stop(idle_seconds=idle_seconds)

async def navigate_cdp_async(url):
    from playwright.async_api import async_playwright
    async with async_playwright() as p:
        browser = await p.chromium.connect_over_cdp(CDP_URL, timeout=3000)
        if not browser.contexts:
            return False
        context = browser.contexts[0]
        # Do not overwrite another user tab, even within the SEO profile.
        target = next((page for page in context.pages if urlparse(page.url).hostname in ('google.com', 'www.google.com') and '/sorry/' in urlparse(page.url).path), None)
        target = target or await context.new_page()
        await target.goto(url)
        return True
        # Playwright exiting disconnects the client; never Browser.close over CDP.

def navigate_cdp(url):
    return asyncio.run(navigate_cdp_async(url))
