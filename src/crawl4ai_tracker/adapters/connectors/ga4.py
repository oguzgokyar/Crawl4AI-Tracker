"""Google Analytics 4 (GA4) connector."""

from __future__ import annotations

from typing import Any

import httpx

from .base import DiscoveredKeyword
from .google_auth import SCOPE_PRESETS, SecretLoader, VerifyCallback, get_google_access_token

GA4_SUMMARIES_URL = "https://analyticsadmin.googleapis.com/v1beta/accountSummaries"
GA4_REPORT_URL = "https://analyticsdata.googleapis.com/v1beta/{property_id}:runReport"


def normalize_property_id(raw_id: str) -> str:
    clean = (raw_id or "").strip()
    if not clean:
        raise ValueError("GA4 Property ID zorunludur (örn: properties/123456789).")
    return clean if clean.startswith("properties/") else f"properties/{clean}"


async def list_ga4_properties(
    vault_id: int, load_secret: SecretLoader, mark_verified: VerifyCallback
) -> list[dict[str, str]]:
    token = await get_google_access_token(
        vault_id, load_secret=load_secret, mark_verified=mark_verified, scopes=SCOPE_PRESETS["ga4"]
    )
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.get(GA4_SUMMARIES_URL, headers={"Authorization": f"Bearer {token}"})
        body = resp.json()
        if resp.status_code != 200:
            msg = (body.get("error") or {}).get("message") or str(body)
            await mark_verified(vault_id, False, f"GA4 Admin hatası ({resp.status_code}): {msg}")
            raise RuntimeError(f"GA4 mülkleri alınamadı: {msg}")
    await mark_verified(vault_id, True, None)
    props: list[dict[str, str]] = []
    for acc in body.get("accountSummaries") or []:
        acc_name = acc.get("displayName", "")
        for p in acc.get("propertySummaries") or []:
            props.append(
                {
                    "property_id": p.get("property", ""),
                    "display_name": p.get("displayName", ""),
                    "account_name": acc_name,
                }
            )
    return props


async def fetch_ga4_insights(
    *,
    vault_id: int,
    property_id: str,
    load_secret: SecretLoader,
    mark_verified: VerifyCallback,
    days: int = 28,
    limit: int = 250,
) -> dict[str, Any]:
    prop = normalize_property_id(property_id)
    token = await get_google_access_token(
        vault_id, load_secret=load_secret, mark_verified=mark_verified, scopes=SCOPE_PRESETS["ga4"]
    )
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    date_range = [{"startDate": f"{max(1, min(int(days), 365))}daysAgo", "endDate": "today"}]
    row_limit = min(max(int(limit), 10), 1000)

    discovered: list[DiscoveredKeyword] = []
    top_landing_pages: list[dict[str, Any]] = []
    seen_kw: set[str] = set()
    url = GA4_REPORT_URL.format(property_id=prop)

    async with httpx.AsyncClient(timeout=25.0) as client:
        r1 = await client.post(
            url,
            headers=headers,
            json={
                "dateRanges": date_range,
                "dimensions": [{"name": "searchTerm"}],
                "metrics": [{"name": "eventCount"}, {"name": "totalUsers"}],
                "orderBys": [{"metric": {"metricName": "eventCount"}, "desc": True}],
                "limit": row_limit,
            },
        )
        b1 = r1.json()
        if r1.status_code in (401, 403):
            msg = (b1.get("error") or {}).get("message") or str(b1)
            await mark_verified(vault_id, False, f"GA4 erişim hatası: {msg}")
            raise RuntimeError(f"GA4 raporu alınamadı: {msg}")
        if r1.status_code == 200:
            for row in b1.get("rows") or []:
                term = (row.get("dimensionValues") or [{}])[0].get("value", "").strip()
                if not term or term in ("(not set)", "(not provided)") or term.lower() in seen_kw:
                    continue
                vals = row.get("metricValues") or []
                events = int(float(vals[0].get("value", 0))) if vals else 0
                users = int(float(vals[1].get("value", 0))) if len(vals) > 1 else 0
                seen_kw.add(term.lower())
                discovered.append(
                    DiscoveredKeyword(
                        keyword=term,
                        source="ga4",
                        sessions=users,
                        impressions=events,
                        intent="site_search",
                        notes=f"Site içi arama ({events} kez, {users} kullanıcı)",
                    )
                )

        r2 = await client.post(
            url,
            headers=headers,
            json={
                "dateRanges": date_range,
                "dimensions": [{"name": "landingPagePlusQueryString"}],
                "metrics": [
                    {"name": "sessions"},
                    {"name": "engagedSessions"},
                    {"name": "conversions"},
                ],
                "dimensionFilter": {
                    "filter": {
                        "fieldName": "sessionDefaultChannelGroup",
                        "stringFilter": {"matchType": "EXACT", "value": "Organic Search"},
                    }
                },
                "orderBys": [{"metric": {"metricName": "sessions"}, "desc": True}],
                "limit": min(row_limit, 100),
            },
        )
        if r2.status_code == 200:
            for row in r2.json().get("rows") or []:
                path = (row.get("dimensionValues") or [{}])[0].get("value", "").strip()
                if not path or path == "(not set)":
                    continue
                vals = row.get("metricValues") or []
                top_landing_pages.append(
                    {
                        "path": path,
                        "sessions": int(float(vals[0].get("value", 0))) if vals else 0,
                        "engaged_sessions": int(float(vals[1].get("value", 0))) if len(vals) > 1 else 0,
                        "conversions": round(float(vals[2].get("value", 0)), 2) if len(vals) > 2 else 0.0,
                    }
                )

        r3 = await client.post(
            url,
            headers=headers,
            json={
                "dateRanges": date_range,
                "dimensions": [{"name": "organicGoogleSearchQuery"}],
                "metrics": [
                    {"name": "organicGoogleSearchClicks"},
                    {"name": "organicGoogleSearchImpressions"},
                    {"name": "organicGoogleSearchAveragePosition"},
                ],
                "orderBys": [{"metric": {"metricName": "organicGoogleSearchImpressions"}, "desc": True}],
                "limit": row_limit,
            },
        )
        if r3.status_code == 200:
            for row in r3.json().get("rows") or []:
                query = (row.get("dimensionValues") or [{}])[0].get("value", "").strip()
                if not query or query in ("(not set)", "(not provided)") or query.lower() in seen_kw:
                    continue
                vals = row.get("metricValues") or []
                seen_kw.add(query.lower())
                discovered.append(
                    DiscoveredKeyword(
                        keyword=query,
                        source="ga4",
                        clicks=int(float(vals[0].get("value", 0))) if vals else 0,
                        impressions=int(float(vals[1].get("value", 0))) if len(vals) > 1 else 0,
                        position=round(float(vals[2].get("value", 0)), 1) if len(vals) > 2 else None,
                        intent="organic_linked",
                        notes="GA4 organik arama raporu",
                    )
                )

    await mark_verified(vault_id, True, None)
    return {"keywords": discovered, "top_landing_pages": top_landing_pages}


GA4_REPORT_TEMPLATES: dict[str, dict[str, Any]] = {
    "overview": {
        "dimensions": ["date"],
        "metrics": ["sessions", "totalUsers", "engagedSessions", "screenPageViews", "conversions"],
        "order_by_dimension": "date",
    },
    "organic_landing_pages": {
        "dimensions": ["landingPagePlusQueryString"],
        "metrics": ["sessions", "engagedSessions", "totalUsers", "conversions"],
        "order_by_metric": "sessions",
        "dimension_filter": {
            "filter": {
                "fieldName": "sessionDefaultChannelGroup",
                "stringFilter": {"matchType": "EXACT", "value": "Organic Search"},
            }
        },
    },
    "channels": {
        "dimensions": ["sessionDefaultChannelGroup"],
        "metrics": ["sessions", "totalUsers", "engagedSessions", "conversions"],
        "order_by_metric": "sessions",
    },
    "site_search": {
        "dimensions": ["searchTerm"],
        "metrics": ["eventCount", "totalUsers"],
        "order_by_metric": "eventCount",
    },
    "top_pages": {
        "dimensions": ["pagePath"],
        "metrics": ["screenPageViews", "sessions", "totalUsers", "conversions"],
        "order_by_metric": "screenPageViews",
    },
}


async def query_ga4_report(
    *,
    vault_id: int,
    property_id: str,
    load_secret: SecretLoader,
    mark_verified: VerifyCallback,
    report: str = "organic_landing_pages",
    days: int = 28,
    limit: int = 50,
) -> dict[str, Any]:
    """Run a safe, read-only GA4 template report for SEO & content intelligence."""
    report_key = (report or "organic_landing_pages").strip().lower()
    tpl = GA4_REPORT_TEMPLATES.get(report_key)
    if not tpl:
        allowed = ", ".join(sorted(GA4_REPORT_TEMPLATES))
        raise ValueError(f"Desteklenmeyen GA4 rapor şablonu '{report_key}'. İzinliler: {allowed}")

    prop = normalize_property_id(property_id)
    token = await get_google_access_token(
        vault_id, load_secret=load_secret, mark_verified=mark_verified, scopes=SCOPE_PRESETS["ga4"]
    )
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    clean_days = max(1, min(int(days), 365))
    row_limit = max(1, min(int(limit), 250))

    dims: list[str] = list(tpl["dimensions"])
    mets: list[str] = list(tpl["metrics"])
    payload: dict[str, Any] = {
        "dateRanges": [{"startDate": f"{clean_days}daysAgo", "endDate": "today"}],
        "dimensions": [{"name": d} for d in dims],
        "metrics": [{"name": m} for m in mets],
        "limit": row_limit,
    }
    if "dimension_filter" in tpl:
        payload["dimensionFilter"] = tpl["dimension_filter"]
    if "order_by_metric" in tpl:
        payload["orderBys"] = [{"metric": {"metricName": tpl["order_by_metric"]}, "desc": True}]
    elif "order_by_dimension" in tpl:
        payload["orderBys"] = [{"dimension": {"dimensionName": tpl["order_by_dimension"]}, "desc": False}]

    url = GA4_REPORT_URL.format(property_id=prop)
    async with httpx.AsyncClient(timeout=25.0) as client:
        resp = await client.post(url, headers=headers, json=payload)
        body = resp.json()
        if resp.status_code != 200:
            msg = (body.get("error") or {}).get("message") or str(body)
            await mark_verified(vault_id, False, f"GA4 rapor hatası ({resp.status_code}): {msg}")
            raise RuntimeError(f"GA4 raporu alınamadı: {msg}")

    await mark_verified(vault_id, True, None)
    rows: list[dict[str, Any]] = []
    totals: dict[str, float] = {m: 0.0 for m in mets}

    for raw in body.get("rows") or []:
        dvals = raw.get("dimensionValues") or []
        mvals = raw.get("metricValues") or []
        item: dict[str, Any] = {}
        skip = False
        for i, d in enumerate(dims):
            val = str(dvals[i].get("value", "")).strip() if i < len(dvals) else ""
            if report_key == "site_search" and val in ("", "(not set)", "(not provided)"):
                skip = True
                break
            item[d] = val
        if skip:
            continue
        for i, m in enumerate(mets):
            raw_num = float(mvals[i].get("value", 0) or 0) if i < len(mvals) else 0.0
            totals[m] += raw_num
            item[m] = round(raw_num, 2) if m == "conversions" else int(round(raw_num))
        rows.append(item)

    clean_totals = {
        m: (round(v, 2) if m == "conversions" else int(round(v))) for m, v in totals.items()
    }
    return {
        "property_id": prop,
        "report": report_key,
        "days": clean_days,
        "totals": clean_totals,
        "row_count": len(rows),
        "rows": rows,
    }
