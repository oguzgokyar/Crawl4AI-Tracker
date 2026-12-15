"""
Google Search Console (Webmaster Tools) Anahtar Kelime Bağlayıcısı
"""

import urllib.parse
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

import aiohttp

from ..google_auth import SCOPE_PRESETS, get_google_access_token
from ..vault import vault_manager
from .base import DiscoveredKeyword

GSC_SITES_URL = "https://www.googleapis.com/webmasters/v3/sites"
GSC_QUERY_URL = "https://searchconsole.googleapis.com/webmasters/v3/sites/{site}/searchAnalytics/query"


async def list_gsc_sites(vault_id: int) -> List[Dict[str, str]]:
    """Hesabın erişebildiği Search Console mülklerini listeler."""
    token = await get_google_access_token(vault_id, scopes=SCOPE_PRESETS["gsc"])
    headers = {"Authorization": f"Bearer {token}"}
    async with aiohttp.ClientSession() as session:
        async with session.get(GSC_SITES_URL, headers=headers, timeout=aiohttp.ClientTimeout(total=20)) as resp:
            body = await resp.json(content_type=None)
            if resp.status != 200:
                msg = (body.get("error") or {}).get("message") or str(body)
                vault_manager.mark_verified(vault_id, False, f"GSC hata ({resp.status}): {msg}")
                raise RuntimeError(f"Search Console siteleri alınamadı: {msg}")
    vault_manager.mark_verified(vault_id, True)
    entries = body.get("siteEntry") or []
    return [
        {
            "site_url": e.get("siteUrl", ""),
            "permission_level": e.get("permissionLevel", ""),
        }
        for e in entries
        if e.get("siteUrl")
    ]


async def fetch_gsc_keywords(
    vault_id: int,
    site_url: str,
    days: int = 28,
    row_limit: int = 500,
    min_impressions: int = 1,
    filter_mode: str = "all",
) -> List[DiscoveredKeyword]:
    """Search Console Search Analytics API üzerinden sorgu ve sayfa performansını çeker."""
    if not site_url or not site_url.strip():
        raise ValueError("Search Console site URL'si zorunludur (örn: sc-domain:example.com veya https://example.com/).")

    token = await get_google_access_token(vault_id, scopes=SCOPE_PRESETS["gsc"])
    end_dt = datetime.now(timezone.utc).date() - timedelta(days=2)
    start_dt = end_dt - timedelta(days=max(1, min(int(days), 480)))

    encoded_site = urllib.parse.quote(site_url.strip(), safe="")
    url = GSC_QUERY_URL.format(site=encoded_site)
    payload = {
        "startDate": start_dt.isoformat(),
        "endDate": end_dt.isoformat(),
        "dimensions": ["query", "page"],
        "rowLimit": min(max(int(row_limit), 10), 5000),
        "dataState": "all",
    }
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

    async with aiohttp.ClientSession() as session:
        async with session.post(url, json=payload, headers=headers, timeout=aiohttp.ClientTimeout(total=30)) as resp:
            body = await resp.json(content_type=None)
            if resp.status != 200:
                msg = (body.get("error") or {}).get("message") or str(body)
                vault_manager.mark_verified(vault_id, False, f"GSC sorgu hatası ({resp.status}): {msg}")
                raise RuntimeError(f"Search Console verisi alınamadı: {msg}")

    vault_manager.mark_verified(vault_id, True)
    rows = body.get("rows") or []

    # Aynı query farklı URL'lerde çıkabilir; en yüksek gösterimli sayfayı temsilci seç ve metrikleri topla
    aggregated: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        keys = row.get("keys") or []
        if not keys:
            continue
        query = keys[0].strip()
        page = keys[1] if len(keys) > 1 else ""
        if not query:
            continue

        clicks = int(row.get("clicks", 0) or 0)
        impressions = int(row.get("impressions", 0) or 0)
        position = float(row.get("position", 0.0) or 0.0)

        existing = aggregated.get(query.lower())
        if not existing:
            aggregated[query.lower()] = {
                "keyword": query,
                "clicks": clicks,
                "impressions": impressions,
                "weighted_pos": position * max(impressions, 1),
                "weight_sum": max(impressions, 1),
                "best_page": page,
                "best_page_imp": impressions,
            }
        else:
            existing["clicks"] += clicks
            existing["impressions"] += impressions
            existing["weighted_pos"] += position * max(impressions, 1)
            existing["weight_sum"] += max(impressions, 1)
            if impressions > existing["best_page_imp"]:
                existing["best_page"] = page
                existing["best_page_imp"] = impressions

    results: List[DiscoveredKeyword] = []
    for item in aggregated.values():
        impr = item["impressions"]
        if impr < min_impressions:
            continue
        clicks = item["clicks"]
        ctr = round((clicks / impr) * 100.0, 2) if impr > 0 else 0.0
        pos = round(item["weighted_pos"] / max(item["weight_sum"], 1), 1)

        if filter_mode == "opportunities":
            # Fırsat filtresi: 4-30 arası sıralama veya düşük CTR yüksek gösterim
            if not ((4.0 <= pos <= 35.0) or (impr >= max(min_impressions, 20) and ctr < 2.0)):
                continue
        elif filter_mode == "top_clicks" and clicks <= 0:
            continue

        note_parts = []
        if 4.0 <= pos <= 20.0 and ctr < 3.0:
            note_parts.append("Hızlı kazanım fırsatı")
        elif pos > 20.0 and impr >= 50:
            note_parts.append("Sayfa 2-3 görünürlüğü")

        results.append(
            DiscoveredKeyword(
                keyword=item["keyword"],
                source="gsc",
                clicks=clicks,
                impressions=impr,
                ctr=ctr,
                position=pos,
                page_url=item["best_page"] or None,
                notes=", ".join(note_parts) if note_parts else None,
            )
        )

    if filter_mode == "top_clicks":
        results.sort(key=lambda x: (x.clicks or 0, x.impressions or 0), reverse=True)
    else:
        results.sort(key=lambda x: (x.impressions or 0, x.clicks or 0), reverse=True)

    return results
