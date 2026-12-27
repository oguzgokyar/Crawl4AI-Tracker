"""Google Search Console connector."""

from __future__ import annotations

import urllib.parse
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from .base import DiscoveredKeyword
from .google_auth import SCOPE_PRESETS, SecretLoader, VerifyCallback, get_google_access_token

GSC_SITES_URL = "https://www.googleapis.com/webmasters/v3/sites"
GSC_QUERY_URL = "https://searchconsole.googleapis.com/webmasters/v3/sites/{site}/searchAnalytics/query"


async def list_gsc_sites(
    vault_id: int, load_secret: SecretLoader, mark_verified: VerifyCallback
) -> list[dict[str, str]]:
    token = await get_google_access_token(
        vault_id, load_secret=load_secret, mark_verified=mark_verified, scopes=SCOPE_PRESETS["gsc"]
    )
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.get(GSC_SITES_URL, headers={"Authorization": f"Bearer {token}"})
        body = resp.json()
        if resp.status_code != 200:
            msg = (body.get("error") or {}).get("message") or str(body)
            await mark_verified(vault_id, False, f"GSC hata ({resp.status_code}): {msg}")
            raise RuntimeError(f"Search Console siteleri alınamadı: {msg}")
    await mark_verified(vault_id, True, None)
    return [
        {
            "site_url": e.get("siteUrl", ""),
            "permission_level": e.get("permissionLevel", ""),
        }
        for e in (body.get("siteEntry") or [])
        if e.get("siteUrl")
    ]


async def fetch_gsc_keywords(
    *,
    vault_id: int,
    site_url: str,
    load_secret: SecretLoader,
    mark_verified: VerifyCallback,
    days: int = 28,
    row_limit: int = 500,
    min_impressions: int = 1,
    filter_mode: str = "all",
) -> list[DiscoveredKeyword]:
    if not site_url.strip():
        raise ValueError("Search Console site URL'si zorunludur.")

    token = await get_google_access_token(
        vault_id, load_secret=load_secret, mark_verified=mark_verified, scopes=SCOPE_PRESETS["gsc"]
    )
    end_dt = datetime.now(UTC).date() - timedelta(days=2)
    start_dt = end_dt - timedelta(days=max(1, min(int(days), 480)))

    url = GSC_QUERY_URL.format(site=urllib.parse.quote(site_url.strip(), safe=""))
    payload = {
        "startDate": start_dt.isoformat(),
        "endDate": end_dt.isoformat(),
        "dimensions": ["query", "page"],
        "rowLimit": min(max(int(row_limit), 10), 5000),
        "dataState": "all",
    }

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            url,
            json=payload,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        )
        body = resp.json()
        if resp.status_code != 200:
            msg = (body.get("error") or {}).get("message") or str(body)
            await mark_verified(vault_id, False, f"GSC sorgu hatası ({resp.status_code}): {msg}")
            raise RuntimeError(f"Search Console verisi alınamadı: {msg}")

    await mark_verified(vault_id, True, None)
    aggregated: dict[str, dict[str, Any]] = {}
    for row in body.get("rows") or []:
        keys = row.get("keys") or []
        if not keys:
            continue
        query = str(keys[0]).strip()
        page = str(keys[1]) if len(keys) > 1 else ""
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

    results: list[DiscoveredKeyword] = []
    for item in aggregated.values():
        impr = item["impressions"]
        if impr < min_impressions:
            continue
        clicks = item["clicks"]
        ctr = round((clicks / impr) * 100.0, 2) if impr > 0 else 0.0
        pos = round(item["weighted_pos"] / max(item["weight_sum"], 1), 1)

        if filter_mode == "opportunities" and not (
            (4.0 <= pos <= 35.0) or (impr >= max(min_impressions, 20) and ctr < 2.0)
        ):
            continue
        if filter_mode == "top_clicks" and clicks <= 0:
            continue

        notes: list[str] = []
        if 4.0 <= pos <= 20.0 and ctr < 3.0:
            notes.append("Hızlı kazanım fırsatı")
        elif pos > 20.0 and impr >= 50:
            notes.append("Sayfa 2-3 görünürlüğü")

        results.append(
            DiscoveredKeyword(
                keyword=item["keyword"],
                source="gsc",
                clicks=clicks,
                impressions=impr,
                ctr=ctr,
                position=pos,
                page_url=item["best_page"] or None,
                notes=", ".join(notes) if notes else None,
            )
        )

    if filter_mode == "top_clicks":
        results.sort(key=lambda x: (x.clicks or 0, x.impressions or 0), reverse=True)
    else:
        results.sort(key=lambda x: (x.impressions or 0, x.clicks or 0), reverse=True)
    return results
