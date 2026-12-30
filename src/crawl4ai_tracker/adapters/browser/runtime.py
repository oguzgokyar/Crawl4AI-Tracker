"""Browser runtime selection: embedded Crawl4AI Playwright Chromium vs shared server CDP."""

from __future__ import annotations

import contextlib
import os
import subprocess
import sys
import threading
from typing import Any

from ...core.config import DEVICE_PROFILES, LANGUAGES, PROJECT_ROOT, get_settings
from .discovery import discover_playwright_installations, required_chromium_dir

_captcha_proc_lock = threading.Lock()
_captcha_proc: subprocess.Popen[Any] | None = None
_runtime_lock = threading.Lock()

_settings = get_settings()
DATA_DIR = str(_settings.data_dir)
SHARED_SCRIPTS_DIR = _settings.shared_scripts_dir
SHARED_BROWSERS_DIR = _settings.shared_browsers_dir
_active_runtime_state: dict[str, str] = {
    "mode": "auto",
    "browsers_path": "",
    "profile_dir": "",
    "cdp_url": _settings.browser_cdp_url.strip(),
    "source": "auto",
}


def default_profile_dir() -> str:
    cfg = get_settings()
    if cfg.browser_profile_dir.strip():
        return os.path.abspath(os.path.expanduser(cfg.browser_profile_dir.strip()))
    return os.path.join(str(cfg.data_dir.resolve()), "chrome_profile_seo")


def configure_playwright_browsers(preferred_path: str | None = None) -> str | None:
    extra = [preferred_path] if preferred_path else None
    report = discover_playwright_installations(extra_paths=extra)
    chosen = report.get("recommended_path")
    if chosen:
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(chosen)
        return str(chosen)
    if preferred_path and os.path.isdir(preferred_path):
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = preferred_path
        return preferred_path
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
    profile = default_profile_dir()
    return "embedded", EmbeddedSEO(profile)


MODE, SEO = _resolve()


def apply_browser_runtime_config(
    *,
    mode: str = "auto",
    browsers_path: str = "",
    profile_dir: str = "",
    cdp_url: str = "",
) -> dict[str, str]:
    """Hot-apply browser path, isolated profile dir, and optional CDP endpoint without restart."""
    clean_mode = (mode or "auto").strip().lower()
    if clean_mode not in ("auto", "custom_path", "cdp"):
        clean_mode = "auto"

    resolved_profile = (
        os.path.abspath(os.path.expanduser(profile_dir.strip()))
        if profile_dir.strip()
        else default_profile_dir()
    )

    with _runtime_lock:
        if isinstance(SEO, EmbeddedSEO):
            SEO.profile = resolved_profile

        effective_path = ""
        effective_cdp = ""
        effective_source = "auto"

        if clean_mode == "cdp":
            effective_cdp = cdp_url.strip()
            effective_source = "cdp"
        elif clean_mode == "custom_path" and browsers_path.strip():
            custom = os.path.abspath(os.path.expanduser(browsers_path.strip()))
            os.environ["PLAYWRIGHT_BROWSERS_PATH"] = custom
            effective_path = custom
            effective_source = "custom_path"
        else:
            chosen = configure_playwright_browsers()
            effective_path = chosen or ""
            report = discover_playwright_installations([effective_path] if effective_path else None)
            matched = next(
                (i for i in report["installations"] if i["path"] == effective_path),
                None,
            )
            effective_source = str(matched["source"]) if matched else "auto"

        _active_runtime_state.update(
            {
                "mode": clean_mode,
                "browsers_path": effective_path,
                "profile_dir": resolved_profile,
                "cdp_url": effective_cdp,
                "source": effective_source,
            }
        )
        return dict(_active_runtime_state)


def get_active_browser_runtime() -> dict[str, str]:
    with _runtime_lock:
        state = dict(_active_runtime_state)
    if not state.get("profile_dir"):
        state["profile_dir"] = str(getattr(SEO, "profile", default_profile_dir()))
    if not state.get("browsers_path") and state.get("mode") != "cdp":
        state["browsers_path"] = os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "")
    return state


def get_active_cdp_url() -> str:
    with _runtime_lock:
        if _active_runtime_state.get("mode") == "cdp":
            return _active_runtime_state.get("cdp_url", "").strip()
    return ""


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
    "apply_browser_runtime_config",
    "build_google_browser_spec",
    "configure_playwright_browsers",
    "default_profile_dir",
    "discover_playwright_installations",
    "ensure_cdp_chrome",
    "get_active_browser_runtime",
    "get_active_cdp_url",
    "get_heavy_job",
    "is_captcha_browser_open",
    "is_server_mode",
    "launch_local_captcha_browser",
    "required_chromium_dir",
]
