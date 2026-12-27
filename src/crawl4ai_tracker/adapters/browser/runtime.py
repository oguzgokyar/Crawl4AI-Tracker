"""Browser runtime selection: embedded Crawl4AI Playwright Chromium vs shared server CDP."""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

from ...core.config import DEVICE_PROFILES, LANGUAGES, PROJECT_ROOT, get_settings

_captcha_proc_lock = threading.Lock()
_captcha_proc: subprocess.Popen[Any] | None = None

_settings = get_settings()
DATA_DIR = str(_settings.data_dir)
SHARED_SCRIPTS_DIR = _settings.shared_scripts_dir
SHARED_BROWSERS_DIR = _settings.shared_browsers_dir


def required_chromium_dir() -> str | None:
    try:
        import playwright

        manifest = Path(playwright.__file__).parent / "driver" / "package" / "browsers.json"
        for browser in json.loads(manifest.read_text(encoding="utf-8")).get("browsers", []):
            if browser.get("name") == "chromium":
                return f"chromium-{browser['revision']}"
    except Exception:
        pass
    return None


def _has_chromium(path: str) -> bool:
    if not path:
        return False
    wanted = required_chromium_dir()
    if wanted:
        return os.path.isdir(os.path.join(path, wanted))
    try:
        return any(
            name.startswith("chromium") and os.path.isdir(os.path.join(path, name))
            for name in os.listdir(path)
        )
    except OSError:
        return False


def configure_playwright_browsers() -> str | None:
    current = os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "")
    if current and _has_chromium(current):
        return current
    if _has_chromium(SHARED_BROWSERS_DIR):
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = SHARED_BROWSERS_DIR
        return SHARED_BROWSERS_DIR
    if current:
        default_cache = os.path.join(os.path.expanduser("~"), ".cache", "ms-playwright")
        if _has_chromium(default_cache):
            os.environ.pop("PLAYWRIGHT_BROWSERS_PATH", None)
    return os.environ.get("PLAYWRIGHT_BROWSERS_PATH")


configure_playwright_browsers()


class EmbeddedSEO:
    """Embedded browser lifecycle stand-in: Crawl4AI owns its Chromium per scan."""

    name = "seo"
    url = None
    vnc_port = None

    def __init__(self, profile: str) -> None:
        self.profile = profile
        self._lock = threading.Lock()

    def available(self) -> bool:
        return False

    def owned_alive(self, state: Any = None) -> bool:
        return False

    def read(self) -> dict[str, Any]:
        return {}

    def start(self, target_url: str | None = None, interactive: bool = True) -> bool:
        return False

    def stop(self, idle_seconds: int | None = None) -> bool:
        return True

    def schedule_idle_cleanup(self, idle_seconds: int = 90) -> bool:
        return False

    @contextlib.contextmanager
    def job(self):
        with self._lock:
            yield


def _load_shared() -> Any | None:
    if not os.path.isfile(os.path.join(SHARED_SCRIPTS_DIR, "browser_lifecycle.py")):
        return None
    if SHARED_SCRIPTS_DIR not in sys.path:
        sys.path.insert(0, SHARED_SCRIPTS_DIR)
    try:
        from browser_lifecycle import SEO  # type: ignore[import-not-found]

        return SEO
    except Exception:
        return None


def _resolve() -> tuple[str, Any]:
    forced = (os.environ.get("SEO_BROWSER_MODE") or "").strip().lower()
    if forced != "embedded":
        shared = _load_shared()
        if shared is not None:
            return "server", shared
    profile = os.path.join(DATA_DIR, "chrome_profile_seo")
    return "embedded", EmbeddedSEO(profile)


MODE, SEO = _resolve()


def is_server_mode() -> bool:
    return MODE == "server"


def get_heavy_job() -> Any | None:
    if not is_server_mode():
        return None
    try:
        from browser_job_coordinator import heavy_job  # type: ignore[import-not-found]

        return heavy_job
    except Exception:
        return None


def ensure_cdp_chrome(target_url: str | None = None, interactive: bool = True) -> bool:
    if not is_server_mode():
        return False
    ok = SEO.start(target_url or "https://www.google.com", interactive=interactive)
    if ok:
        SEO.schedule_idle_cleanup(900)
    return bool(ok)


def build_google_browser_spec(device: str = "desktop", language: str = "tr") -> dict[str, Any]:
    """Return consistent browser fingerprint/profile args shared by scanner, checker, and solver."""
    dev_cfg = DEVICE_PROFILES.get(device.lower(), DEVICE_PROFILES["desktop"])
    lang_cfg = LANGUAGES.get(language.lower(), LANGUAGES["tr"])
    locale = lang_cfg["accept_language"].split(",")[0].strip() or "tr-TR"
    return {
        "user_agent": dev_cfg["user_agent"],
        "viewport": dict(dev_cfg["viewport"]),
        "locale": locale,
        "accept_language": lang_cfg["accept_language"],
        "is_mobile": bool(dev_cfg["is_mobile"]),
        "args": ["--no-sandbox", "--disable-dev-shm-usage"],
    }


def is_captcha_browser_open() -> bool:
    """Return True if the local visible CAPTCHA verification browser is still running."""
    global _captcha_proc
    with _captcha_proc_lock:
        if _captcha_proc is None:
            return False
        if _captcha_proc.poll() is None:
            return True
        _captcha_proc = None
        return False


def launch_local_captcha_browser(
    url: str = "https://www.google.com/search?q=seo&hl=tr&gl=tr",
    language: str = "tr",
) -> dict[str, bool]:
    """Open a visible Playwright Chromium window on desktop OS to manually solve Google CAPTCHA."""
    global _captcha_proc
    with _captcha_proc_lock:
        if _captcha_proc is not None and _captcha_proc.poll() is None:
            return {"launched": False, "already_open": True}

        os.makedirs(SEO.profile, exist_ok=True)
        spec = build_google_browser_spec("desktop", language)
        code = (
            "import asyncio\n"
            "from playwright.async_api import async_playwright\n"
            "async def _run():\n"
            "    async with async_playwright() as p:\n"
            "        ctx = await p.chromium.launch_persistent_context(\n"
            f"            {SEO.profile!r},\n"
            "            headless=False,\n"
            f"            user_agent={spec['user_agent']!r},\n"
            f"            viewport={spec['viewport']!r},\n"
            f"            locale={spec['locale']!r},\n"
            f"            extra_http_headers={{'Accept-Language': {spec['accept_language']!r}}},\n"
            f"            args={spec['args']!r},\n"
            "        )\n"
            "        page = ctx.pages[0] if ctx.pages else await ctx.new_page()\n"
            f"        await page.goto({url!r})\n"
            "        try:\n"
            "            await page.wait_for_event('close', timeout=300000)\n"
            "        except Exception:\n"
            "            pass\n"
            "        await ctx.close()\n"
            "asyncio.run(_run())\n"
        )
        _captcha_proc = subprocess.Popen([sys.executable, "-c", code])
        return {"launched": True, "already_open": False}


__all__ = [
    "DATA_DIR",
    "MODE",
    "PROJECT_ROOT",
    "SEO",
    "build_google_browser_spec",
    "ensure_cdp_chrome",
    "get_heavy_job",
    "is_captcha_browser_open",
    "is_server_mode",
    "launch_local_captcha_browser",
    "required_chromium_dir",
]
