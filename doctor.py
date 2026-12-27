"""Installation health check for Crawl4AI + Playwright/Chromium.

Usage (from the directory that contains the ``seo_rank_tracker`` folder):

    python -m seo_rank_tracker.doctor          # full check incl. a real headless crawl
    python -m seo_rank_tracker.doctor --quick  # packages + Chromium binary only

Exit code 0 = healthy, 1 = something is missing (the message says what to run).
"""
import argparse
import asyncio
import importlib.metadata as md
import os
import sys

OK, FAIL = "✅", "❌"


def _check_packages():
    ok = True
    for dist in ("crawl4ai", "playwright", "aiohttp", "beautifulsoup4"):
        try:
            print(f"{OK} {dist} {md.version(dist)}")
        except md.PackageNotFoundError:
            print(f"{FAIL} {dist} kurulu değil -> pip install -r requirements.txt")
            ok = False
    return ok


def _chromium_path():
    # Read the path without starting a Playwright driver (avoids event-loop noise).
    from seo_rank_tracker.browser_runtime import _required_chromium_dir
    import platform
    base = os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or {
        "Windows": os.path.join(os.environ.get("LOCALAPPDATA", ""), "ms-playwright"),
        "Darwin": os.path.expanduser("~/Library/Caches/ms-playwright"),
    }.get(platform.system(), os.path.expanduser("~/.cache/ms-playwright"))
    build = _required_chromium_dir() or "chromium"
    return os.path.join(base, build)


def _check_chromium():
    try:
        path = _chromium_path()
    except Exception as exc:
        print(f"{FAIL} Playwright Chromium yolu alınamadı: {exc}")
        return False
    if not path or not os.path.exists(path):
        print(f"{FAIL} Chromium bulunamadı ({path}) -> python -m playwright install --with-deps chromium")
        return False
    print(f"{OK} Chromium: {path}")
    return True


async def _crawl_probe():
    from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig, CacheMode
    browser = BrowserConfig(headless=True, extra_args=["--no-sandbox", "--disable-dev-shm-usage"])
    run = CrawlerRunConfig(cache_mode=CacheMode.BYPASS, page_timeout=30000)
    async with AsyncWebCrawler(config=browser) as crawler:
        result = await crawler.arun("https://example.com", config=run)
    return bool(result.success) and "Example Domain" in (result.html or "")


def _check_crawl():
    try:
        ok = asyncio.run(_crawl_probe())
    except Exception as exc:
        print(f"{FAIL} Crawl4AI headless tarama başarısız: {exc}")
        print("   Linux'ta sistem kütüphaneleri eksik olabilir -> python -m playwright install-deps chromium")
        return False
    print(f"{OK if ok else FAIL} Crawl4AI + Chromium gerçek tarama (example.com)")
    return ok


def _ensure_package_alias():
    import importlib.util
    this_dir = os.path.dirname(os.path.abspath(__file__))
    parent_dir = os.path.dirname(this_dir)
    if parent_dir not in sys.path:
        sys.path.insert(0, parent_dir)
    if "seo_rank_tracker" not in sys.modules:
        init_file = os.path.join(this_dir, "__init__.py")
        if os.path.isfile(init_file):
            spec = importlib.util.spec_from_file_location(
                "seo_rank_tracker",
                init_file,
                submodule_search_locations=[this_dir],
            )
            if spec and spec.loader:
                mod = importlib.util.module_from_spec(spec)
                sys.modules["seo_rank_tracker"] = mod
                spec.loader.exec_module(mod)


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

    parser = argparse.ArgumentParser(description="Crawl4AI/Playwright kurulum kontrolü")
    parser.add_argument("--quick", action="store_true", help="Gerçek tarama yapmadan yalnızca paket ve Chromium kontrolü")
    args = parser.parse_args(argv)

    _ensure_package_alias()
    from seo_rank_tracker.browser_runtime import MODE, SEO
    print(f"{OK} Python {sys.version.split()[0]}")
    print(f"{OK} Tarayıcı modu: {MODE} (profil: {SEO.profile})")

    healthy = _check_packages() and _check_chromium()
    if healthy and not args.quick:
        healthy = _check_crawl()
    print(("\n✅ Kurulum sağlıklı." if healthy else "\n❌ Kurulum eksik; yukarıdaki komutları çalıştırın."))
    return 0 if healthy else 1


if __name__ == "__main__":
    sys.exit(main())
