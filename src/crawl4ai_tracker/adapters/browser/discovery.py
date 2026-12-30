"""Auto-discovery and compatibility inspection for existing Playwright Chromium installations."""

from __future__ import annotations

import json
import os
import platform
from pathlib import Path
from typing import Any

from ...core.config import get_settings


def required_chromium_dir() -> str | None:
    """Return the exact Playwright Chromium folder name expected by the installed playwright wheel."""
    try:
        import playwright

        manifest = Path(playwright.__file__).parent / "driver" / "package" / "browsers.json"
        for browser in json.loads(manifest.read_text(encoding="utf-8")).get("browsers", []):
            if browser.get("name") == "chromium":
                return f"chromium-{browser['revision']}"
    except Exception:
        pass
    return None


def _default_os_playwright_cache() -> str:
    sys_name = platform.system()
    if sys_name == "Windows":
        return os.path.join(os.environ.get("LOCALAPPDATA", ""), "ms-playwright")
    if sys_name == "Darwin":
        return os.path.expanduser("~/Library/Caches/ms-playwright")
    return os.path.expanduser("~/.cache/ms-playwright")


def _candidate_browser_dirs(extra_paths: list[str] | None = None) -> list[tuple[str, str]]:
    """Return ordered, deduplicated ``(path, source_label)`` candidate directories."""
    settings = get_settings()
    raw: list[tuple[str, str]] = []
    for p in extra_paths or []:
        if p and p.strip():
            raw.append((p.strip(), "custom"))

    env_path = os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "").strip()
    if env_path:
        raw.append((env_path, "env"))

    if settings.shared_browsers_dir:
        raw.append((settings.shared_browsers_dir, "shared"))

    raw.extend(
        [
            ("/shared-browsers", "shared"),
            ("/opt/data/browsers", "shared"),
            ("/ms-playwright", "container"),
            (_default_os_playwright_cache(), "user_cache"),
            ("/root/.cache/ms-playwright", "user_cache"),
        ]
    )

    seen: set[str] = set()
    out: list[tuple[str, str]] = []
    for path_str, source in raw:
        if not path_str:
            continue
        norm = os.path.normpath(os.path.abspath(os.path.expanduser(path_str)))
        key = norm.lower() if os.name == "nt" else norm
        if key in seen:
            continue
        seen.add(key)
        out.append((norm, source))
    return out


def _inspect_browser_dir(
    path_str: str, source: str, wanted_dir: str | None
) -> dict[str, Any] | None:
    if not os.path.isdir(path_str):
        return None
    try:
        entries = sorted(os.listdir(path_str))
    except OSError:
        return None

    chromium_dirs = [
        e
        for e in entries
        if (e.startswith("chromium-") or e.startswith("chromium_headless_shell-"))
        and os.path.isdir(os.path.join(path_str, e))
    ]
    if not chromium_dirs:
        return None

    wanted_rev = wanted_dir.split("-", 1)[1] if wanted_dir and "-" in wanted_dir else None
    has_exact = False
    if wanted_dir:
        has_exact = (
            wanted_dir in chromium_dirs
            or (
                wanted_rev is not None
                and f"chromium_headless_shell-{wanted_rev}" in chromium_dirs
            )
        )
    else:
        has_exact = bool(chromium_dirs)

    read_only = not os.access(path_str, os.W_OK)
    return {
        "path": path_str,
        "source": source,
        "revisions": chromium_dirs,
        "compatible": has_exact,
        "read_only": read_only,
    }


def discover_playwright_installations(
    extra_paths: list[str] | None = None,
) -> dict[str, Any]:
    """Scan host/container standard paths for existing Playwright Chromium installations."""
    wanted = required_chromium_dir()
    found: list[dict[str, Any]] = []
    for path_str, source in _candidate_browser_dirs(extra_paths):
        info = _inspect_browser_dir(path_str, source, wanted)
        if info is not None:
            found.append(info)

    # Prefer shared/env compatible directories over container-local ones to avoid duplicates
    compatible = [f for f in found if f["compatible"]]
    recommended: str | None = None
    if compatible:
        preferred = next(
            (f for f in compatible if f["source"] in ("custom", "shared", "env")),
            compatible[0],
        )
        recommended = str(preferred["path"])

    return {
        "required_revision": wanted or "chromium",
        "recommended_path": recommended,
        "installations": found,
    }


def find_compatible_browsers_path(extra_paths: list[str] | None = None) -> str | None:
    """Return the best compatible Playwright browsers root path, if one already exists."""
    return discover_playwright_installations(extra_paths).get("recommended_path")
