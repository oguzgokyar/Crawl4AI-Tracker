"""Domain normalization utilities."""

from __future__ import annotations

import re
import urllib.parse


def normalize_domain(domain: str) -> str:
    """Normalize a raw domain or URL into a clean lowercase hostname."""
    raw = (domain or "").strip().lower()
    if not raw:
        return ""
    if "://" in raw:
        raw = urllib.parse.urlparse(raw).netloc.lower()
    else:
        raw = raw.split("/")[0].split("?")[0].split("#")[0]
    if ":" in raw:
        raw = raw.split(":")[0]
    if raw.startswith("www."):
        raw = raw[4:]
    cleaned = re.sub(r"[^a-z0-9._-]", "", raw).strip(".")
    return cleaned
