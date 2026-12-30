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


ALLOWED_GSC_DIMENSIONS = frozenset({"query", "page", "country", "device", "date"})


def _build_gsc_filters(
    query_contains: str | None, page_contains: str | None
) -> list[dict[str, Any]]:
    filters: list[dict[str, Any]] = []
    if query_contains and query_contains.strip():
        filters.append(
            {
                "dimension": "query",
                "operator": "contains",
                "expression": query_contains.strip(),
            }
        )
    if page_contains and page_contains.strip():
        filters.append(
            {
                "dimension": "page",
                "operator": "contains",
                "expression": page_contains.strip(),
            }
        )
    return [{"filters": filters}] if filters else []


def _summarize_gsc_rows(
    raw_rows: list[dict[str, Any]], dimensions: list[str]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    total_clicks = 0
    total_impressions = 0
    weighted_pos = 0.0
    weight_sum = 0

    for row in raw_rows:
        keys = row.get("keys") or []
        clicks = int(row.get("clicks", 0) or 0)
        impressions = int(row.get("impressions", 0) or 0)
        ctr = round(float(row.get("ctr", 0.0) or 0.0) * 100.0, 2)
        position = round(float(row.get("position", 0.0) or 0.0), 2)
        total_clicks += clicks
        total_impressions += impressions
        w = max(impressions, 1)
        weighted_pos += position * w
        weight_sum += w

        entry: dict[str, Any] = {}
        for idx, dim in enumerate(dimensions):
            entry[dim] = str(keys[idx]) if idx < len(keys) else ""
        entry.update(
            {
                "clicks": clicks,
                "impressions": impressions,
                "ctr": ctr,
                "position": position,
            }
        )
        rows.append(entry)

    totals = {
        "clicks": total_clicks,
        "impressions": total_impressions,
        "ctr": round((total_clicks / total_impressions) * 100.0, 2) if total_impressions else 0.0,
        "avg_position": round(weighted_pos / weight_sum, 2) if weight_sum else 0.0,
        "row_count": len(rows),
    }
    return rows, totals


async def query_gsc_analytics(
    *,
    vault_id: int,
    site_url: str,
    load_secret: SecretLoader,
    mark_verified: VerifyCallback,
    days: int = 28,
    start_date: str | None = None,
    end_date: str | None = None,
    dimensions: list[str] | None = None,
    query_contains: str | None = None,
    page_contains: str | None = None,
    row_limit: int = 100,
    compare_previous: bool = False,
) -> dict[str, Any]:
    """Run a flexible read-only Google Search Console Search Analytics query."""
    clean_site = site_url.strip()
    if not clean_site:
        raise ValueError("Search Console site URL'si zorunludur.")

    dims = [d.strip().lower() for d in (dimensions or ["query"]) if d and d.strip()]
    dims = [d for d in dims if d in ALLOWED_GSC_DIMENSIONS] or ["query"]

    if start_date and end_date:
        start_dt = datetime.strptime(start_date.strip(), "%Y-%m-%d").date()
        end_dt = datetime.strptime(end_date.strip(), "%Y-%m-%d").date()
    else:
        end_dt = datetime.now(UTC).date() - timedelta(days=2)
        start_dt = end_dt - timedelta(days=max(1, min(int(days), 480)) - 1)
    if start_dt > end_dt:
        start_dt, end_dt = end_dt, start_dt

    token = await get_google_access_token(
        vault_id, load_secret=load_secret, mark_verified=mark_verified, scopes=SCOPE_PRESETS["gsc"]
    )
    url = GSC_QUERY_URL.format(site=urllib.parse.quote(clean_site, safe=""))
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    filter_groups = _build_gsc_filters(query_contains, page_contains)
    limit = min(max(int(row_limit), 1), 250)

    def _payload(s_iso: str, e_iso: str) -> dict[str, Any]:
        body: dict[str, Any] = {
            "startDate": s_iso,
            "endDate": e_iso,
            "dimensions": dims,
            "rowLimit": limit,
            "dataState": "all",
        }
        if filter_groups:
            body["dimensionFilterGroups"] = filter_groups
        return body

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(url, json=_payload(start_dt.isoformat(), end_dt.isoformat()), headers=headers)
        body = resp.json()
        if resp.status_code != 200:
            msg = (body.get("error") or {}).get("message") or str(body)
            await mark_verified(vault_id, False, f"GSC sorgu hatası ({resp.status_code}): {msg}")
            raise RuntimeError(f"Search Console verisi alınamadı: {msg}")

        rows, totals = _summarize_gsc_rows(body.get("rows") or [], dims)
        comparison: dict[str, Any] | None = None

        if compare_previous:
            span = (end_dt - start_dt).days + 1
            prev_end = start_dt - timedelta(days=1)
            prev_start = prev_end - timedelta(days=span - 1)
            prev_resp = await client.post(
                url,
                json=_payload(prev_start.isoformat(), prev_end.isoformat()),
                headers=headers,
            )
            if prev_resp.status_code == 200:
                _, prev_totals = _summarize_gsc_rows(prev_resp.json().get("rows") or [], dims)
                prev_clicks = int(prev_totals["clicks"])
                prev_impr = int(prev_totals["impressions"])
                comparison = {
                    "previous_start_date": prev_start.isoformat(),
                    "previous_end_date": prev_end.isoformat(),
                    "previous_totals": prev_totals,
                    "clicks_diff": int(totals["clicks"]) - prev_clicks,
                    "clicks_pct": round(((int(totals["clicks"]) - prev_clicks) / prev_clicks) * 100.0, 2)
                    if prev_clicks
                    else None,
                    "impressions_diff": int(totals["impressions"]) - prev_impr,
                    "impressions_pct": round(
                        ((int(totals["impressions"]) - prev_impr) / prev_impr) * 100.0, 2
                    )
                    if prev_impr
                    else None,
                    "ctr_diff": round(float(totals["ctr"]) - float(prev_totals["ctr"]), 2),
                    "position_diff": round(
                        float(prev_totals["avg_position"]) - float(totals["avg_position"]), 2
                    ),
                }

    await mark_verified(vault_id, True, None)
    return {
        "site_url": clean_site,
        "start_date": start_dt.isoformat(),
        "end_date": end_dt.isoformat(),
        "dimensions": dims,
        "totals": totals,
        "comparison": comparison,
        "rows": rows,
    }
