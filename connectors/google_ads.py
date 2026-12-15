"""
Google Ads REST API Bağlayıcısı
1) Keyword Planner (generateKeywordIdeas) ile hacim & rekabet verili anahtar kelime fikirleri
2) search_term_view ile reklamlarda dönüşüm/tıklama alan gerçek arama terimleri
"""

from typing import Any, Dict, List, Optional

import aiohttp

from ..google_auth import SCOPE_PRESETS, get_google_access_token, get_google_ads_credentials
from ..vault import vault_manager
from .base import DiscoveredKeyword

GOOGLE_ADS_API_VERSION = "v18"
ADS_BASE = f"https://googleads.googleapis.com/{GOOGLE_ADS_API_VERSION}"

GEO_TARGETS = {
    "tr": "geoTargetConstants/2792",
    "us": "geoTargetConstants/2840",
    "de": "geoTargetConstants/2276",
    "uk": "geoTargetConstants/2826",
}

LANGUAGE_TARGETS = {
    "tr": "languageConstants/1037",
    "en": "languageConstants/1000",
    "de": "languageConstants/1001",
}


def _clean_cid(customer_id: str) -> str:
    clean = (customer_id or "").replace("-", "").strip()
    if not clean.isdigit():
        raise ValueError("Google Ads Customer ID 10 haneli sayı olmalıdır (örn: 123-456-7890).")
    return clean


def _build_ads_headers(token: str, developer_token: str, login_customer_id: str = "") -> Dict[str, str]:
    headers = {
        "Authorization": f"Bearer {token}",
        "developer-token": developer_token,
        "Content-Type": "application/json",
    }
    if login_customer_id:
        headers["login-customer-id"] = login_customer_id.replace("-", "").strip()
    return headers


def _extract_ads_error(body: Any, status: int) -> str:
    if isinstance(body, list) and body:
        body = body[0]
    if isinstance(body, dict):
        err = body.get("error") or {}
        if isinstance(err, dict):
            details = err.get("details") or []
            if details and isinstance(details[0], dict):
                errors = details[0].get("errors") or []
                if errors and isinstance(errors[0], dict):
                    return errors[0].get("message") or err.get("message") or f"HTTP {status}"
            return err.get("message") or f"HTTP {status}"
    return f"HTTP {status}"


async def list_accessible_customers(vault_id: int) -> List[str]:
    """Hesabın erişebildiği Google Ads müşteri ID'lerini listeler."""
    creds = get_google_ads_credentials(vault_id)
    token = await get_google_access_token(creds["oauth_vault_id"], scopes=SCOPE_PRESETS["google_ads"])
    headers = _build_ads_headers(token, creds["developer_token"], creds["login_customer_id"])
    url = f"{ADS_BASE}/customers:listAccessibleCustomers"

    async with aiohttp.ClientSession() as session:
        async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=20)) as resp:
            body = await resp.json(content_type=None)
            if resp.status != 200:
                msg = _extract_ads_error(body, resp.status)
                vault_manager.mark_verified(vault_id, False, f"Google Ads hatası: {msg}")
                raise RuntimeError(f"Google Ads hesapları alınamadı: {msg}")

    vault_manager.mark_verified(vault_id, True)
    names = body.get("resourceNames") or []
    return [n.replace("customers/", "") for n in names]


async def generate_keyword_ideas(
    vault_id: int,
    customer_id: str,
    domain_url: Optional[str] = None,
    seed_keywords: Optional[List[str]] = None,
    location_code: str = "tr",
    language_code: str = "tr",
    limit: int = 200,
    login_customer_id: str = "",
) -> List[DiscoveredKeyword]:
    """Google Ads Keyword Planner (generateKeywordIdeas) üzerinden hacimli kelime fikirleri üretir."""
    cid = _clean_cid(customer_id)
    creds = get_google_ads_credentials(vault_id)
    token = await get_google_access_token(creds["oauth_vault_id"], scopes=SCOPE_PRESETS["google_ads"])
    login_cid = login_customer_id or creds["login_customer_id"]
    headers = _build_ads_headers(token, creds["developer_token"], login_cid)

    clean_seeds = [k.strip() for k in (seed_keywords or []) if k and k.strip()][:20]
    clean_url = (domain_url or "").strip()
    if clean_url and not clean_url.startswith(("http://", "https://")):
        clean_url = f"https://{clean_url}"

    if not clean_seeds and not clean_url:
        raise ValueError("Keyword Planner için domain URL'si veya en az bir tohum kelime gereklidir.")

    payload: Dict[str, Any] = {
        "language": LANGUAGE_TARGETS.get(language_code.lower(), LANGUAGE_TARGETS["tr"]),
        "geoTargetConstants": [GEO_TARGETS.get(location_code.lower(), GEO_TARGETS["tr"])],
        "keywordPlanNetwork": "GOOGLE_SEARCH",
        "pageSize": min(max(int(limit), 10), 1000),
    }
    if clean_seeds and clean_url:
        payload["keywordAndUrlSeed"] = {"url": clean_url, "keywords": clean_seeds}
    elif clean_seeds:
        payload["keywordSeed"] = {"keywords": clean_seeds}
    else:
        payload["urlSeed"] = {"url": clean_url}

    url = f"{ADS_BASE}/customers/{cid}:generateKeywordIdeas"
    async with aiohttp.ClientSession() as session:
        async with session.post(url, json=payload, headers=headers, timeout=aiohttp.ClientTimeout(total=30)) as resp:
            body = await resp.json(content_type=None)
            if resp.status != 200:
                msg = _extract_ads_error(body, resp.status)
                vault_manager.mark_verified(vault_id, False, f"Keyword Planner hatası: {msg}")
                raise RuntimeError(f"Google Ads Keyword Planner hatası: {msg}")

    vault_manager.mark_verified(vault_id, True)
    results: List[DiscoveredKeyword] = []
    for item in (body.get("results") or [])[:limit]:
        text = (item.get("text") or "").strip()
        if not text:
            continue
        metrics = item.get("keywordIdeaMetrics") or {}
        vol = metrics.get("avgMonthlySearches")
        low_micros = metrics.get("lowTopOfPageBidMicros")
        high_micros = metrics.get("highTopOfPageBidMicros")
        results.append(
            DiscoveredKeyword(
                keyword=text,
                source="google_ads",
                search_volume=int(vol) if vol is not None else None,
                competition=metrics.get("competition"),
                cpc_low=round(int(low_micros) / 1_000_000, 2) if low_micros is not None else None,
                cpc_high=round(int(high_micros) / 1_000_000, 2) if high_micros is not None else None,
                notes="Keyword Planner fikri",
            )
        )

    results.sort(key=lambda x: x.search_volume or 0, reverse=True)
    return results


async def fetch_ads_search_terms(
    vault_id: int,
    customer_id: str,
    days: int = 30,
    limit: int = 300,
    login_customer_id: str = "",
) -> List[DiscoveredKeyword]:
    """Aktif/geçmiş kampanyalardan search_term_view arama terimlerini çeker."""
    cid = _clean_cid(customer_id)
    creds = get_google_ads_credentials(vault_id)
    token = await get_google_access_token(creds["oauth_vault_id"], scopes=SCOPE_PRESETS["google_ads"])
    login_cid = login_customer_id or creds["login_customer_id"]
    headers = _build_ads_headers(token, creds["developer_token"], login_cid)

    date_clause = "LAST_7_DAYS" if days <= 7 else ("LAST_14_DAYS" if days <= 14 else "LAST_30_DAYS")
    gaql = (
        "SELECT search_term_view.search_term, metrics.impressions, metrics.clicks, metrics.conversions "
        "FROM search_term_view "
        f"WHERE segments.date DURING {date_clause} "
        "ORDER BY metrics.impressions DESC "
        f"LIMIT {min(max(int(limit), 10), 1000)}"
    )

    url = f"{ADS_BASE}/customers/{cid}/googleAds:searchStream"
    async with aiohttp.ClientSession() as session:
        async with session.post(url, json={"query": gaql}, headers=headers, timeout=aiohttp.ClientTimeout(total=30)) as resp:
            body = await resp.json(content_type=None)
            if resp.status != 200:
                msg = _extract_ads_error(body, resp.status)
                vault_manager.mark_verified(vault_id, False, f"Search Terms hatası: {msg}")
                raise RuntimeError(f"Google Ads arama terimleri alınamadı: {msg}")

    vault_manager.mark_verified(vault_id, True)
    chunks = body if isinstance(body, list) else [body]
    aggregated: Dict[str, Dict[str, Any]] = {}
    for chunk in chunks:
        for row in chunk.get("results") or []:
            term = ((row.get("searchTermView") or {}).get("searchTerm") or "").strip()
            if not term:
                continue
            m = row.get("metrics") or {}
            impr = int(m.get("impressions", 0) or 0)
            clicks = int(m.get("clicks", 0) or 0)
            conv = float(m.get("conversions", 0.0) or 0.0)
            cur = aggregated.get(term.lower())
            if not cur:
                aggregated[term.lower()] = {
                    "keyword": term,
                    "impressions": impr,
                    "clicks": clicks,
                    "conversions": conv,
                }
            else:
                cur["impressions"] += impr
                cur["clicks"] += clicks
                cur["conversions"] += conv

    results = [
        DiscoveredKeyword(
            keyword=v["keyword"],
            source="google_ads",
            impressions=v["impressions"],
            clicks=v["clicks"],
            conversions=round(v["conversions"], 2),
            ctr=round((v["clicks"] / v["impressions"]) * 100.0, 2) if v["impressions"] > 0 else 0.0,
            notes="Ads kampanya arama terimi",
        )
        for v in aggregated.values()
    ]
    results.sort(key=lambda x: (x.conversions or 0, x.clicks or 0, x.impressions or 0), reverse=True)
    return results
