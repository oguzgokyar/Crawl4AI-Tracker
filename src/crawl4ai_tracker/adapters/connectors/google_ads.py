"""Google Ads Keyword Planner & Search Terms connector."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx

from .base import DiscoveredKeyword
from .google_auth import SCOPE_PRESETS, SecretLoader, VerifyCallback, get_google_access_token

ADS_BASE = "https://googleads.googleapis.com/v23"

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
        raise ValueError("Google Ads Customer ID 10 haneli sayı olmalıdır.")
    return clean


def _safe_json(resp: httpx.Response) -> Any:
    try:
        return resp.json()
    except ValueError:
        text = (resp.text or "").strip()
        snippet = text[:180].replace("\n", " ")
        return {"error": {"message": f"HTTP {resp.status_code}: Geçersiz JSON yanıtı ({snippet})"}}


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


async def _ads_creds(vault_id: int, load_secret: SecretLoader) -> dict[str, Any]:
    secret = await load_secret(vault_id)
    if not secret:
        raise ValueError(f"Google Ads Vault kaydı bulunamadı (id={vault_id}).")
    if secret["provider"] != "google_ads":
        raise ValueError("Seçilen Vault kaydı Google Ads sağlayıcısı değil.")
    payload = secret["payload"]
    oauth_id = int(payload["oauth_vault_id"]) if payload.get("oauth_vault_id") else vault_id
    return {
        "developer_token": payload.get("developer_token", ""),
        "login_customer_id": (payload.get("login_customer_id") or "").replace("-", "").strip(),
        "oauth_vault_id": oauth_id,
    }


def _ads_headers(token: str, developer_token: str, login_cid: str = "") -> dict[str, str]:
    headers = {
        "Authorization": f"Bearer {token}",
        "developer-token": developer_token,
        "Content-Type": "application/json",
    }
    if login_cid:
        headers["login-customer-id"] = login_cid.replace("-", "").strip()
    return headers


async def list_accessible_customers(
    vault_id: int, load_secret: SecretLoader, mark_verified: VerifyCallback
) -> list[str]:
    creds = await _ads_creds(vault_id, load_secret)
    token = await get_google_access_token(
        creds["oauth_vault_id"],
        load_secret=load_secret,
        mark_verified=mark_verified,
        scopes=SCOPE_PRESETS["google_ads"],
    )
    headers = _ads_headers(token, creds["developer_token"], creds["login_customer_id"])
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.get(f"{ADS_BASE}/customers:listAccessibleCustomers", headers=headers)
        body = _safe_json(resp)
        if resp.status_code != 200:
            msg = _extract_ads_error(body, resp.status_code)
            await mark_verified(vault_id, False, f"Google Ads hatası: {msg}")
            raise RuntimeError(f"Google Ads hesapları alınamadı: {msg}")
    await mark_verified(vault_id, True, None)
    return [n.replace("customers/", "") for n in (body.get("resourceNames") or [])]


async def generate_keyword_ideas(
    *,
    vault_id: int,
    customer_id: str,
    load_secret: SecretLoader,
    mark_verified: VerifyCallback,
    domain_url: str | None = None,
    seed_keywords: list[str] | None = None,
    location_code: str = "tr",
    language_code: str = "tr",
    limit: int = 200,
    login_customer_id: str = "",
) -> list[DiscoveredKeyword]:
    cid = _clean_cid(customer_id)
    creds = await _ads_creds(vault_id, load_secret)
    token = await get_google_access_token(
        creds["oauth_vault_id"],
        load_secret=load_secret,
        mark_verified=mark_verified,
        scopes=SCOPE_PRESETS["google_ads"],
    )
    headers = _ads_headers(token, creds["developer_token"], login_customer_id or creds["login_customer_id"])

    clean_seeds = [k.strip() for k in (seed_keywords or []) if k and k.strip()][:20]
    clean_url = (domain_url or "").strip()
    if clean_url and not clean_url.startswith(("http://", "https://")):
        clean_url = f"https://{clean_url}"
    if not clean_seeds and not clean_url:
        raise ValueError("Keyword Planner için domain URL'si veya en az bir tohum kelime gereklidir.")

    payload: dict[str, Any] = {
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

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            f"{ADS_BASE}/customers/{cid}:generateKeywordIdeas", json=payload, headers=headers
        )
        body = _safe_json(resp)
        if resp.status_code != 200:
            msg = _extract_ads_error(body, resp.status_code)
            await mark_verified(vault_id, False, f"Keyword Planner hatası: {msg}")
            raise RuntimeError(f"Google Ads Keyword Planner hatası: {msg}")

    await mark_verified(vault_id, True, None)
    results: list[DiscoveredKeyword] = []
    for item in (body.get("results") or [])[:limit]:
        text = (item.get("text") or "").strip()
        if not text:
            continue
        metrics = item.get("keywordIdeaMetrics") or {}
        vol = metrics.get("avgMonthlySearches")
        low = metrics.get("lowTopOfPageBidMicros")
        high = metrics.get("highTopOfPageBidMicros")
        results.append(
            DiscoveredKeyword(
                keyword=text,
                source="google_ads",
                search_volume=int(vol) if vol is not None else None,
                competition=metrics.get("competition"),
                cpc_low=round(int(low) / 1_000_000, 2) if low is not None else None,
                cpc_high=round(int(high) / 1_000_000, 2) if high is not None else None,
                notes="Keyword Planner fikri",
            )
        )
    results.sort(key=lambda x: x.search_volume or 0, reverse=True)
    return results


async def fetch_ads_search_terms(
    *,
    vault_id: int,
    customer_id: str,
    load_secret: SecretLoader,
    mark_verified: VerifyCallback,
    days: int = 30,
    limit: int = 300,
    login_customer_id: str = "",
) -> list[DiscoveredKeyword]:
    cid = _clean_cid(customer_id)
    creds = await _ads_creds(vault_id, load_secret)
    token = await get_google_access_token(
        creds["oauth_vault_id"],
        load_secret=load_secret,
        mark_verified=mark_verified,
        scopes=SCOPE_PRESETS["google_ads"],
    )
    headers = _ads_headers(token, creds["developer_token"], login_customer_id or creds["login_customer_id"])

    date_clause = "LAST_7_DAYS" if days <= 7 else ("LAST_14_DAYS" if days <= 14 else "LAST_30_DAYS")
    gaql = (
        "SELECT search_term_view.search_term, metrics.impressions, metrics.clicks, metrics.conversions "
        f"FROM search_term_view WHERE segments.date DURING {date_clause} "
        f"ORDER BY metrics.impressions DESC LIMIT {min(max(int(limit), 10), 1000)}"
    )

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            f"{ADS_BASE}/customers/{cid}/googleAds:searchStream", json={"query": gaql}, headers=headers
        )
        body = _safe_json(resp)
        if resp.status_code != 200:
            msg = _extract_ads_error(body, resp.status_code)
            await mark_verified(vault_id, False, f"Search Terms hatası: {msg}")
            raise RuntimeError(f"Google Ads arama terimleri alınamadı: {msg}")

    await mark_verified(vault_id, True, None)
    chunks = body if isinstance(body, list) else [body]
    aggregated: dict[str, dict[str, Any]] = {}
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


async def fetch_keyword_historical_metrics(
    *,
    vault_id: int,
    customer_id: str,
    keywords: list[str],
    load_secret: SecretLoader,
    mark_verified: VerifyCallback,
    location_code: str = "tr",
    language_code: str = "tr",
    login_customer_id: str = "",
) -> dict[str, dict[str, Any]]:
    """Fetch exact monthly search volume, competition, and CPC bids for a keyword list."""
    cid = _clean_cid(customer_id)
    creds = await _ads_creds(vault_id, load_secret)
    token = await get_google_access_token(
        creds["oauth_vault_id"],
        load_secret=load_secret,
        mark_verified=mark_verified,
        scopes=SCOPE_PRESETS["google_ads"],
    )
    headers = _ads_headers(token, creds["developer_token"], login_customer_id or creds["login_customer_id"])

    unique_kws: list[str] = []
    seen_low: set[str] = set()
    for kw in keywords:
        clean_kw = kw.strip()
        if clean_kw and clean_kw.lower() not in seen_low:
            seen_low.add(clean_kw.lower())
            unique_kws.append(clean_kw)

    if not unique_kws:
        return {}

    metrics_by_norm: dict[str, dict[str, Any]] = {}
    chunk_size = 10000

    async with httpx.AsyncClient(timeout=45.0) as client:
        for idx in range(0, len(unique_kws), chunk_size):
            if idx > 0:
                await asyncio.sleep(1.1)
            chunk = unique_kws[idx : idx + chunk_size]
            payload: dict[str, Any] = {
                "keywords": chunk,
                "language": LANGUAGE_TARGETS.get(language_code.lower(), LANGUAGE_TARGETS["tr"]),
                "geoTargetConstants": [GEO_TARGETS.get(location_code.lower(), GEO_TARGETS["tr"])],
                "keywordPlanNetwork": "GOOGLE_SEARCH",
            }
            resp = await client.post(
                f"{ADS_BASE}/customers/{cid}:generateKeywordHistoricalMetrics",
                json=payload,
                headers=headers,
            )
            body = _safe_json(resp)
            if resp.status_code != 200:
                msg = _extract_ads_error(body, resp.status_code)
                await mark_verified(vault_id, False, f"Historical Metrics hatası: {msg}")
                raise RuntimeError(f"Google Ads metrik hatası: {msg}")

            for item in body.get("results") or []:
                text = str(item.get("text") or "").strip()
                km = item.get("keywordMetrics") or {}
                vol = km.get("avgMonthlySearches")
                comp_idx = km.get("competitionIndex")
                low = km.get("lowTopOfPageBidMicros")
                high = km.get("highTopOfPageBidMicros")
                parsed_metric = {
                    "search_volume": int(vol) if vol is not None else None,
                    "competition": str(km.get("competition") or "").strip() or None,
                    "competition_index": int(comp_idx) if comp_idx is not None else None,
                    "cpc_low": round(int(low) / 1_000_000, 2) if low is not None else None,
                    "cpc_high": round(int(high) / 1_000_000, 2) if high is not None else None,
                }
                if text:
                    metrics_by_norm[text.lower()] = parsed_metric
                for variant in item.get("closeVariants") or []:
                    v_clean = str(variant or "").strip().lower()
                    if v_clean and v_clean not in metrics_by_norm:
                        metrics_by_norm[v_clean] = parsed_metric

    await mark_verified(vault_id, True, None)
    return metrics_by_norm


async def fetch_ads_campaigns(
    *,
    vault_id: int,
    customer_id: str,
    load_secret: SecretLoader,
    mark_verified: VerifyCallback,
    days: int = 30,
    limit: int = 100,
    login_customer_id: str = "",
) -> list[dict[str, Any]]:
    """Fetch read-only Google Ads campaign performance summary via GAQL."""
    cid = _clean_cid(customer_id)
    creds = await _ads_creds(vault_id, load_secret)
    token = await get_google_access_token(
        creds["oauth_vault_id"],
        load_secret=load_secret,
        mark_verified=mark_verified,
        scopes=SCOPE_PRESETS["google_ads"],
    )
    headers = _ads_headers(token, creds["developer_token"], login_customer_id or creds["login_customer_id"])

    date_clause = "LAST_7_DAYS" if days <= 7 else ("LAST_14_DAYS" if days <= 14 else "LAST_30_DAYS")
    row_limit = min(max(int(limit), 1), 250)
    gaql = (
        "SELECT campaign.id, campaign.name, campaign.status, campaign.advertising_channel_type, "
        "metrics.impressions, metrics.clicks, metrics.cost_micros, metrics.conversions, metrics.ctr "
        f"FROM campaign WHERE segments.date DURING {date_clause} "
        f"ORDER BY metrics.impressions DESC LIMIT {row_limit}"
    )

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            f"{ADS_BASE}/customers/{cid}/googleAds:searchStream", json={"query": gaql}, headers=headers
        )
        body = _safe_json(resp)
        if resp.status_code != 200:
            msg = _extract_ads_error(body, resp.status_code)
            await mark_verified(vault_id, False, f"Campaigns hatası: {msg}")
            raise RuntimeError(f"Google Ads kampanyaları alınamadı: {msg}")

    await mark_verified(vault_id, True, None)
    chunks = body if isinstance(body, list) else [body]
    campaigns: list[dict[str, Any]] = []
    for chunk in chunks:
        for row in chunk.get("results") or []:
            c = row.get("campaign") or {}
            m = row.get("metrics") or {}
            cost_micros = int(m.get("costMicros", 0) or 0)
            campaigns.append(
                {
                    "id": str(c.get("id") or ""),
                    "name": str(c.get("name") or ""),
                    "status": str(c.get("status") or ""),
                    "channel": str(c.get("advertisingChannelType") or ""),
                    "impressions": int(m.get("impressions", 0) or 0),
                    "clicks": int(m.get("clicks", 0) or 0),
                    "ctr": round(float(m.get("ctr", 0.0) or 0.0) * 100.0, 2),
                    "cost": round(cost_micros / 1_000_000, 2),
                    "conversions": round(float(m.get("conversions", 0.0) or 0.0), 2),
                }
            )
    return campaigns
