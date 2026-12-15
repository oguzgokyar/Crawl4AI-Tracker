"""Lokal / Vitrin uyumlu başlatıcı (sunucu yollarını etkilemez)."""

import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))


def _ensure_utf8_io() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _ensure_package_alias() -> None:
    if "seo_rank_tracker" in sys.modules:
        return
    init_file = os.path.join(ROOT, "__init__.py")
    spec = importlib.util.spec_from_file_location(
        "seo_rank_tracker",
        init_file,
        submodule_search_locations=[ROOT],
    )
    if spec and spec.loader:
        module = importlib.util.module_from_spec(spec)
        sys.modules["seo_rank_tracker"] = module
        spec.loader.exec_module(module)


def main() -> None:
    _ensure_utf8_io()
    _ensure_package_alias()

    from aiohttp import web
    from seo_rank_tracker.dashboard import create_app

    port = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("PORT", "8080"))
    print(f"Crawl4AI Tracker başlatılıyor: http://localhost:{port}", flush=True)
    web.run_app(create_app(), host="127.0.0.1", port=port, print=None)


if __name__ == "__main__":
    main()
