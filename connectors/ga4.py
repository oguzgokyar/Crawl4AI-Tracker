"""
Google Analytics 4 (GA4) Data API & Admin API Bağlayıcısı
Site içi arama terimleri, organik açılış sayfaları ve (bağlıysa) organik arama sorgularını çeker.
"""

from typing import Any, Dict, List

import aiohttp

from ..google_auth import SCOPE_PRESETS, get_google_access_token
from ..vault import vault_manager
from .base import DiscoveredKeyword

GA4_SUMMARIES_URL = "https://analyticsadmin.googleapis.com/v1beta/accountSummaries"
GA4_REPORT_URL = "https://analyticsdata.googleapis.com/v1beta/{property_id}:runReport"


def normalize_property_id(raw_id: str) -> str:
    clean = (raw_id or "").strip()
    if not clean:
        raise ValueError("GA4 Property ID zorunludur (örn: properties/123456789 veya 123456789).")
    return clean if clean.startswith("properties/") else f"properties/{clean}"


async def list_ga4_properties(vault_id: int) -> List[Dict[str, str]]:
    """Yetkili GA4 hesap özetleri içinden property listesini döner."""
    token = await get_google_access_token(vault_id, scopes=SCOPE_PRESETS["ga4"])
    headers = {"Authorization": f"Bearer {token}"}
    async with aiohttp.ClientSession() as session:
        async with session.get(GA4_SUMMARIES_URL, headers=headers, timeout=aiohttp.ClientTimeout(total=20)) as resp:
            body = await resp.json(content_type=None)
            if resp.status != 200:
                msg = (body.get("error") or {}).get("message") or str(body)
                vault_manager.mark_verified(vault_id, False, f"GA4 Admin hatası ({resp.status}): {msg}")
                raise RuntimeError(f"GA4 mülkleri alınamadı: {msg}")

    vault_manager.mark_verified(vault_id, True)
    props: List[Dict[str, str]] = []
    for acc in body.get("accountSummaries") or []:
        acc_name = acc.get("displayName", "")
        for p in acc.get("propertySummaries") or []:
            props.append({
                "property_id": p.get("property", ""),
                "display_name": p.get("displayName", ""),
                "account_name": acc_name,
            })
    return props


async def _run_ga4_report(
    session: aiohttp.ClientSession,
    headers: Dict[str, str],
    prop_id: str,
    payload: Dict[str, Any],
) -> Dict[str, Any]:
    url = GA4_REPORT_URL.format(property_id=prop_id)
    async with session.post(url, json=payload, headers=headers, timeout=aiohttp.ClientTimeout(total=25)) as resp:
        body = await resp.json(content_type=None)
        return {"status": resp.status, "body": body}


async def fetch_ga4_insights(
    vault_id: int,
    property_id: str,
    days: int = 28,
    limit: int = 250,
) -> Dict[str, Any]:
    """
    GA4'ten:
    1) Site içi arama terimlerini (`searchTerm`)
    2) Organik açılış sayfalarını (`landingPagePlusQueryString`)
    3) Bağlıysa `organicGoogleSearchQuery` sorgularını çeker.
    """
    prop = normalize_property_id(property_id)
    token = await get_google_access_token(vault_id, scopes=SCOPE_PRESETS["ga4"])
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    date_range = [{"startDate": f"{max(1, min(int(days), 365))}daysAgo", "endDate": "today"}]
    row_limit = min(max(int(limit), 10), 1000)

    discovered: List[DiscoveredKeyword] = []
    top_landing_pages: List[Dict[str, Any]] = []
    seen_kw = set()

    async with aiohttp.ClientSession() as session:
        # 1. Site İçi Arama Terimleri
        search_term_req = {
            "dateRanges": date_range,
            "dimensions": [{"name": "searchTerm"}],
            "metrics": [{"name": "eventCount"}, {"name": "totalUsers"}],
            "orderBys": [{"metric": {"metricName": "eventCount"}, "desc": True}],
            "limit": row_limit,
        }
        r1 = await _run_ga4_report(session, headers, prop, search_term_req)
        if r1["status"] == 403 or r1["status"] == 401:
            msg = (r1["body"].get("error") or {}).get("message") or str(r1["body"])
            vault_manager.mark_verified(vault_id, False, f"GA4 erişim hatası: {msg}")
            raise RuntimeError(f"GA4 raporu alınamadı: {msg}")

        if r1["status"] == 200:
            for row in r1["body"].get("rows") or []:
                term = (row.get("dimensionValues") or [{}])[0].get("value", "").strip()
                if not term or term in ("(not set)", "(not provided)"):
                    continue
                vals = row.get("metricValues") or []
                events = int(float(vals[0].get("value", 0))) if len(vals) > 0 else 0
                users = int(float(vals[1].get("value", 0))) if len(vals) > 1 else 0
                if term.lower() not in seen_kw:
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

        # 2. En Çok Organik Trafik Alan Açılış Sayfaları
        landing_req = {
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
        }
        r2 = await _run_ga4_report(session, headers, prop, landing_req)
        if r2["status"] == 200:
            for row in r2["body"].get("rows") or []:
                page_path = (row.get("dimensionValues") or [{}])[0].get("value", "").strip()
                if not page_path or page_path == "(not set)":
                    continue
                vals = row.get("metricValues") or []
                sessions = int(float(vals[0].get("value", 0))) if len(vals) > 0 else 0
                engaged = int(float(vals[1].get("value", 0))) if len(vals) > 1 else 0
                convs = float(vals[2].get("value", 0)) if len(vals) > 2 else 0.0
                top_landing_pages.append({
                    "path": page_path,
                    "sessions": sessions,
                    "engaged_sessions": engaged,
                    "conversions": round(convs, 2),
                })

        # 3. GA4-GSC Bağlantısı Varsa Organik Arama Sorguları
        gsc_linked_req = {
            "dateRanges": date_range,
            "dimensions": [{"name": "organicGoogleSearchQuery"}],
            "metrics": [
                {"name": "organicGoogleSearchClicks"},
                {"name": "organicGoogleSearchImpressions"},
                {"name": "organicGoogleSearchAveragePosition"},
            ],
            "orderBys": [{"metric": {"metricName": "organicGoogleSearchImpressions"}, "desc": True}],
            "limit": row_limit,
        }
        r3 = await _run_ga4_report(session, headers, prop, gsc_linked_req)
        if r3["status"] == 200:
            for row in r3["body"].get("rows") or []:
                query = (row.get("dimensionValues") or [{}])[0].get("value", "").strip()
                if not query or query in ("(not set)", "(not provided)"):
                    continue
                vals = row.get("metricValues") or []
                clicks = int(float(vals[0].get("value", 0))) if len(vals) > 0 else 0
                impr = int(float(vals[1].get("value", 0))) if len(vals) > 1 else 0
                pos = round(float(vals[2].get("value", 0)), 1) if len(vals) > 2 else None
                if query.lower() not in seen_kw:
                    seen_kw.add(query.lower())
                    discovered.append(
                        DiscoveredKeyword(
                            keyword=query,
                            source="ga4",
                            clicks=clicks,
                            impressions=impr,
                            position=pos,
                            intent="organic_linked",
                            notes="GA4 organik arama raporu",
                        )
                    )

    vault_manager.mark_verified(vault_id, True)
    return {
        "keywords": discovered,
        "top_landing_pages": top_landing_pages,
    }
