"""Lokal / Vitrin uyumlu gözetimli (supervised) FastAPI + SPA başlatıcı."""

from __future__ import annotations

import os
import sys

from crawl4ai_tracker.core.supervisor import run_supervised_server


def _ensure_utf8_io() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def main() -> None:
    _ensure_utf8_io()
    port = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("PORT", "8080"))
    host = os.environ.get("SEO_HOST", "127.0.0.1")
    raise SystemExit(run_supervised_server(host=host, port=port))


if __name__ == "__main__":
    main()
