"""Lokal / Vitrin uyumlu FastAPI + SPA başlatıcı."""

from __future__ import annotations

import os
import sys

import uvicorn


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
    print(f"Crawl4AI Tracker v2 başlatılıyor: http://{host}:{port}", flush=True)
    uvicorn.run(
        "crawl4ai_tracker.main:app",
        host=host,
        port=port,
        log_level="info",
    )


if __name__ == "__main__":
    main()
