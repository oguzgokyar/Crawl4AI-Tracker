"""Browser runtime selection: shared server browser vs. embedded Crawl4AI Chromium.

Two modes, chosen automatically:

* ``server``   - The host provides ``browser_lifecycle`` (shared Chromium over CDP
  :9223 with noVNC for CAPTCHA solving) in ``SEO_SHARED_SCRIPTS_DIR``
  (default ``/opt/data/scripts``). Behaviour is identical to the original code.
* ``embedded`` - No shared lifecycle is available (fresh GitHub install, Docker,
  Windows/macOS). Crawl4AI launches its own Playwright Chromium; nothing outside
  the project is required.

Override with ``SEO_BROWSER_MODE=server|embedded``.
"""
import contextlib
import os
import sys
import threading

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
SHARED_SCRIPTS_DIR = os.environ.get("SEO_SHARED_SCRIPTS_DIR", "/opt/data/scripts")
SHARED_BROWSERS_DIR = os.environ.get("SEO_SHARED_BROWSERS_DIR", "/opt/data/browsers")
DATA_DIR = os.environ.get("SEO_DATA_DIR") or os.path.join(PROJECT_DIR, "data")


def _required_chromium_dir():
    """Directory name Playwright expects for its Chromium build, e.g. ``chromium-1234``."""
    try:
        import json
        import playwright
        manifest = os.path.join(os.path.dirname(playwright.__file__), "driver", "package", "browsers.json")
        with open(manifest) as fh:
            for browser in json.load(fh).get("browsers", []):
                if browser.get("name") == "chromium":
                    return f"chromium-{browser['revision']}"
    except Exception:
        pass
    return None


def _has_chromium(path):
    """True if ``path`` holds the Chromium build this Playwright version needs."""
    if not path:
        return False
    wanted = _required_chromium_dir()
    if wanted:
        return os.path.isdir(os.path.join(path, wanted))
    try:
        names = os.listdir(path)
    except OSError:
        return False
    return any(
        name.startswith("chromium") and os.path.isdir(os.path.join(path, name))
        for name in names
    )


def configure_playwright_browsers():
    """Pick a PLAYWRIGHT_BROWSERS_PATH that actually contains this Playwright's Chromium build.

    Order: a valid user-provided PLAYWRIGHT_BROWSERS_PATH, then the host's shared
    browsers dir (``SEO_SHARED_BROWSERS_DIR``, default ``/opt/data/browsers``), then
    Playwright's default cache (``~/.cache/ms-playwright``) where
    ``python -m playwright install chromium`` puts it on fresh installs.
    """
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
    """Lifecycle stand-in: Crawl4AI owns and closes its browser per scan."""

    name = "seo"
    url = None
    vnc_port = None

    def __init__(self, profile):
        self.profile = profile
        self._lock = threading.Lock()

    def available(self):
        return False

    def owned_alive(self, state=None):
        return False

    def read(self):
        return {}

    def start(self, target_url=None, interactive=True):
        return False

    def stop(self, idle_seconds=None):
        return True

    def schedule_idle_cleanup(self, idle_seconds=90):
        return False

    @contextlib.contextmanager
    def job(self):
        # One embedded scan at a time per process, so two scans never share a profile.
        with self._lock:
            yield


def _load_shared():
    if not os.path.isfile(os.path.join(SHARED_SCRIPTS_DIR, "browser_lifecycle.py")):
        return None
    if SHARED_SCRIPTS_DIR not in sys.path:
        sys.path.insert(0, SHARED_SCRIPTS_DIR)
    try:
        from browser_lifecycle import SEO  # noqa: WPS433 (host-provided module)
        return SEO
    except Exception as exc:  # pragma: no cover - depends on host
        print(f"[BrowserRuntime] Paylaşılan browser_lifecycle yüklenemedi: {exc}")
        return None


def _resolve():
    forced = (os.environ.get("SEO_BROWSER_MODE") or "").strip().lower()
    if forced != "embedded":
        shared = _load_shared()
        if shared is not None:
            return "server", shared
        if forced == "server":
            print("[BrowserRuntime] SEO_BROWSER_MODE=server istendi ama browser_lifecycle bulunamadı; gömülü moda geçiliyor.")
    profile = os.path.join(DATA_DIR, "chrome_profile_seo")
    print(f"[BrowserRuntime] Gömülü mod: Crawl4AI kendi Playwright Chromium'unu kullanacak (profil: {profile})")
    return "embedded", EmbeddedSEO(profile)


MODE, SEO = _resolve()


def is_server_mode():
    return MODE == "server"


def get_heavy_job():
    """Shared heavy-job coordinator if the host provides it, else ``None``."""
    if not is_server_mode():
        return None
    try:
        from browser_job_coordinator import heavy_job
        return heavy_job
    except Exception:
        return None
