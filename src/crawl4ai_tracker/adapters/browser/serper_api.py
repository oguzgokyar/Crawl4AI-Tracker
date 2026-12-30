"""Serper.dev Google SERP JSON API client and SERP feature extractor."""

from __future__ import annotations

import urllib.parse
from typing import Any

import httpx

from ...core.config import LOCATIONS
from ..engines.base import BaseEngine, SearchResultItem, SerpFeatures

SERPER_ENDPOINTS: dict[str, str] = {
    "web": "https://google.serper.dev/search",
    "images": "https://google.serper.dev/images",
    "videos": "https://google.serper.dev/videos",
    "shopping": "https://google.serper.dev/shopping",
}

_SERPER_RESULT_KEYS: dict[str, tuple[str, str]] = {
    "web": ("organic", "organic"),
    "images": ("images", "image"),
    "videos": ("videos", "video"),
    "shopping": ("shopping", "shopping"),
}


def _extract_domain(url: str, fallback: str = "") -> str:
    domain = BaseEngine.clean_domain(url)
    if domain:
        return domain
    raw = (fallback or "").strip().lower()
    if raw.startswith("www."):
        raw = raw[4:]
    return raw.split("/")[0].split(":")[0].strip(".")


def _safe_error_text(resp: httpx.Response) -> str:
    try:
        data = resp.json()
        if isinstance(data, dict):
            msg = data.get("message") or data.get("error")
            if msg:
                return str(msg)[:220]
    except Exception:
        pass
    return resp.text[:220]


async def test_serper_key(api_key: str) -> dict[str, Any]:
    """Validate a Serper.dev API key with a lightweight 1-result query."""
    clean_key = api_key.strip()
    if not clean_key:
        return {"success": False, "status_code": 0, "message": "Serper.dev API Key zorunludur."}

    headers = {
        "X-API-KEY": clean_key,
        "Content-Type": "application/json",
    }
    payload = {"q": "google", "gl": "tr", "hl": "tr", "num": 1}
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.post(SERPER_ENDPOINTS["web"], headers=headers, json=payload)
            if resp.status_code == 200:
                data = resp.json()
                organic = data.get("organic") or []
                credits_used = int(data.get("credits") or 1)
                first_title = organic[0].get("title", "") if organic else ""
                return {
                    "success": True,
                    "status_code": 200,
                    "message": (
                        f"Serper.dev bağlantısı başarılı! "
                        f"({len(organic)} sonuç, {credits_used} kredi)"
                    ),
                    "search_title": first_title,
                }
            err = _safe_error_text(resp)
            return {
                "success": False,
                "status_code": resp.status_code,
                "message": f"Serper.dev HTTP {resp.status_code}: {err}",
            }
    except Exception as exc:
        return {"success": False, "status_code": 0, "message": f"Serper.dev bağlantı hatası: {exc}"}


async def search_serper_page(
    *,
    api_key: str,
    keyword: str,
    location: str = "tr",
    language: str = "tr",
    search_type: str = "web",
    page: int = 1,
    num: int = 10,
) -> tuple[int, list[SearchResultItem], dict[str, Any], int, str | None]:
    """Query one page of Google SERP results via Serper.dev.

    Returns ``(status_code, items, raw_data, credits_used, error_message)``.
    """
    stype = search_type.lower().strip()
    endpoint = SERPER_ENDPOINTS.get(stype, SERPER_ENDPOINTS["web"])
    result_key, serp_type = _SERPER_RESULT_KEYS.get(stype, ("organic", "organic"))
    loc_data = LOCATIONS.get(location.lower().strip(), LOCATIONS["tr"])
    gl = str(loc_data.get("google_gl") or location.lower().strip() or "tr")
    hl = language.lower().strip() or "tr"

    headers = {
        "X-API-KEY": api_key.strip(),
        "Content-Type": "application/json",
    }
    payload: dict[str, Any] = {
        "q": keyword,
        "gl": gl,
        "hl": hl,
        "num": max(1, min(num, 100)),
        "page": max(1, page),
    }

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(endpoint, headers=headers, json=payload)
    except Exception as exc:
        return 0, [], {}, 0, f"Serper.dev bağlantı hatası: {exc}"

    if resp.status_code != 200:
        return resp.status_code, [], {}, 0, _safe_error_text(resp)

    try:
        data = resp.json()
        if not isinstance(data, dict):
            return 502, [], {}, 0, "Serper.dev geçersiz JSON yanıtı döndü."
    except Exception as exc:
        return 502, [], {}, 0, f"Serper.dev JSON ayrıştırma hatası: {exc}"

    credits_used = max(1, int(data.get("credits") or 1))
    raw_items = data.get(result_key) or []
    items: list[SearchResultItem] = []
    start_rank = (max(1, page) - 1) * max(1, num) + 1

    for offset, entry in enumerate(raw_items):
        if not isinstance(entry, dict):
            continue
        link = str(entry.get("link") or entry.get("imageUrl") or "").strip()
        domain = _extract_domain(link, str(entry.get("domain") or ""))
        if not domain or domain == "google.com" or domain.endswith(".google.com"):
            continue
        title = str(entry.get("title") or domain).strip()
        pos = entry.get("position")
        rank = int(pos) if isinstance(pos, int) and pos > 0 else start_rank + offset
        items.append(
            SearchResultItem(
                rank=rank,
                title=title[:80] if title else domain,
                domain=domain,
                url=link or f"https://{domain}",
                serp_type=serp_type,
            )
        )

    return 200, items, data, credits_used, None


def extract_serper_features(raw_data: dict[str, Any], target_domain: str) -> SerpFeatures:
    """Derive SerpFeatures flags from a Serper.dev web SERP JSON payload."""
    features = SerpFeatures()
    if not raw_data:
        return features

    clean_target = BaseEngine.normalize_target_domain(target_domain)
    brand_slug = clean_target.split(".")[0] if clean_target else ""

    places = raw_data.get("places") or []
    if isinstance(places, list) and clean_target:
        for idx, place in enumerate(places, 1):
            if not isinstance(place, dict):
                continue
            blob = " ".join(
                str(place.get(k) or "") for k in ("website", "title", "address", "link")
            ).lower()
            if clean_target in blob or (len(brand_slug) >= 4 and brand_slug in blob):
                features.maps = True
                features.maps_position = int(place.get("position") or idx)
                break

    if raw_data.get("answerBox") or raw_data.get("featuredSnippet"):
        features.featured_snippet = True

    if raw_data.get("images"):
        features.images_pack = True

    organic = raw_data.get("organic") or []
    if raw_data.get("videos") or any(
        isinstance(o, dict) and "youtube.com/watch" in str(o.get("link") or "").lower()
        for o in organic
    ):
        features.video_pack = True

    if raw_data.get("aiOverview") or raw_data.get("ai_overview"):
        features.ai_overview = True

    if brand_slug and len(brand_slug) >= 3:
        social_hosts = (
            ("instagram.com", "Instagram"),
            ("facebook.com", "Facebook"),
            ("linkedin.com", "LinkedIn"),
            ("twitter.com", "X"),
            ("x.com", "X"),
        )
        socials: list[str] = []
        candidate_links = [
            str(o.get("link") or "") for o in organic if isinstance(o, dict) and o.get("link")
        ]
        kg = raw_data.get("knowledgeGraph")
        if isinstance(kg, dict):
            if kg.get("website"):
                candidate_links.append(str(kg["website"]))
            attrs = kg.get("attributes")
            if isinstance(attrs, dict):
                candidate_links.extend(str(v) for v in attrs.values() if isinstance(v, str))
        for href in candidate_links:
            host = _extract_domain(href)
            href_low = urllib.parse.unquote(href).lower()
            if not host:
                continue
            for soc, label in social_hosts:
                if (
                    BaseEngine.domains_match(host, soc)
                    and (clean_target in href_low or brand_slug in href_low)
                    and label not in socials
                ):
                    socials.append(label)
        features.social_profiles = socials

    return features
