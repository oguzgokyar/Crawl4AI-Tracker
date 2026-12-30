"""Stateless instant SERP lookup (Serper.dev pool) and one-call SEO Content Brief builder."""

from __future__ import annotations

import os
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from ...adapters.browser.serper_api import extract_serper_features, search_serper_page
from ...adapters.engines.base import BaseEngine
from ...core.config import Settings, get_settings
from ...core.domain import normalize_domain
from ...core.exceptions import AppError, ValidationError
from ..rankings import service as rankings_service
from ..vault import service as vault_service
from . import analytics_service
from .cache import get_or_compute
from .schemas import (
    AgentContentBriefRequest,
    AgentGscQueryRequest,
    AgentKeywordMetricsRequest,
    AgentPaaItem,
    AgentSerpOrganicItem,
    AgentSerpQueryRequest,
    AgentSerpQueryResponse,
)


async def _acquire_serper_key(session: AsyncSession) -> tuple[int | None, str]:
    pool_row = await vault_service.get_next_available_google_key(session)
    if pool_row is not None and pool_row.api_key.strip():
        return pool_row.id, pool_row.api_key.strip()
    env_key = os.environ.get("SERPER_API_KEY", "").strip()
    if env_key:
        return None, env_key
    raise ValidationError(
        "Aktif Serper.dev API anahtarı bulunamadı veya günlük kota doldu. "
        "Ayarlar > API Havuzu üzerinden Serper.dev anahtarı ekleyin."
    )


def _extract_paa(raw_data: dict[str, Any]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for entry in raw_data.get("peopleAlsoAsk") or []:
        if not isinstance(entry, dict):
            continue
        q = str(entry.get("question") or "").strip()
        if not q:
            continue
        out.append(
            {
                "question": q,
                "snippet": str(entry.get("snippet") or "").strip()[:300],
                "title": str(entry.get("title") or "").strip()[:120],
                "link": str(entry.get("link") or "").strip(),
            }
        )
    return out[:10]


def _extract_related_searches(raw_data: dict[str, Any]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for entry in raw_data.get("relatedSearches") or []:
        q = str(entry.get("query") if isinstance(entry, dict) else entry).strip()
        if q and q.lower() not in seen:
            seen.add(q.lower())
            out.append(q)
    return out[:12]


def _extract_snippets_by_url(raw_data: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for entry in raw_data.get("organic") or []:
        if not isinstance(entry, dict):
            continue
        link = str(entry.get("link") or "").strip()
        snippet = str(entry.get("snippet") or "").strip()
        if link and snippet:
            out[link] = snippet[:320]
    return out


async def run_instant_serp_query(
    session: AsyncSession,
    req: AgentSerpQueryRequest,
    *,
    settings: Settings | None = None,
) -> AgentSerpQueryResponse:
    cfg = settings or get_settings()
    clean_kw = req.keyword.strip()
    if not clean_kw:
        raise ValidationError("Anahtar kelime boş olamaz.")

    clean_target = normalize_domain(req.target_domain) if req.target_domain else None
    loc = req.location.lower().strip() or "tr"
    lang = req.language.lower().strip() or "tr"

    params = {
        "keyword": clean_kw.lower(),
        "location": loc,
        "language": lang,
        "search_type": req.search_type,
        "limit": req.limit,
    }

    async def _fetch_serp() -> dict[str, Any]:
        key_id, api_key = await _acquire_serper_key(session)
        status, items, raw_data, credits_used, err = await search_serper_page(
            api_key=api_key,
            keyword=clean_kw,
            location=loc,
            language=lang,
            search_type=req.search_type,
            page=1,
            num=req.limit,
        )
        if key_id is not None:
            await vault_service.increment_google_key_usage(
                session,
                key_id,
                count=credits_used if status == 200 else 0,
                error_msg=None if status == 200 else (err or f"HTTP {status}"),
            )
        if status != 200:
            raise AppError(f"Serper.dev SERP sorgusu başarısız ({status}): {err}", status_code=502)

        snippets = _extract_snippets_by_url(raw_data)
        organic = [
            {
                "rank": it.rank,
                "title": it.title,
                "domain": it.domain,
                "url": it.url,
                "snippet": snippets.get(it.url, ""),
            }
            for it in items[: req.limit]
        ]
        return {
            "credits_used": credits_used,
            "results": organic,
            "people_also_ask": _extract_paa(raw_data),
            "related_searches": _extract_related_searches(raw_data),
            "raw_data_features": {
                "answerBox": bool(raw_data.get("answerBox") or raw_data.get("featuredSnippet")),
                "images": bool(raw_data.get("images")),
                "videos": bool(raw_data.get("videos")),
                "aiOverview": bool(raw_data.get("aiOverview") or raw_data.get("ai_overview")),
                "places": raw_data.get("places") or [],
                "knowledgeGraph": raw_data.get("knowledgeGraph") or {},
                "organic": raw_data.get("organic") or [],
            },
        }

    payload, cached = await get_or_compute(
        session,
        namespace="serp",
        params=params,
        ttl_seconds=cfg.agent_serp_cache_ttl,
        force_refresh=req.force_refresh,
        fetcher=_fetch_serp,
    )

    results = [AgentSerpOrganicItem(**r) for r in (payload.get("results") or [])]
    target_found = False
    target_rank: int | None = None
    target_url: str | None = None
    if clean_target:
        for item in results:
            if BaseEngine.domains_match(item.domain, clean_target):
                target_found = True
                target_rank = item.rank
                target_url = item.url
                break

    raw_feat = payload.get("raw_data_features") or {}
    serp_features = extract_serper_features(raw_feat, clean_target or "").to_dict()

    ads_metrics: dict[str, Any] | None = None
    if req.include_metrics:
        try:
            m_res = await analytics_service.run_keyword_metrics_query(
                session,
                AgentKeywordMetricsRequest(
                    keywords=[clean_kw],
                    domain=clean_target,
                    location=loc,
                    language=lang,
                    force_refresh=req.force_refresh,
                ),
                settings=cfg,
            )
            m_list = m_res.get("metrics") or []
            if m_list:
                ads_metrics = m_list[0]
        except Exception as exc:
            ads_metrics = {"available": False, "reason": str(exc)}

    return AgentSerpQueryResponse(
        keyword=clean_kw,
        location=loc,
        language=lang,
        search_type=req.search_type,
        cached=cached,
        credits_used=0 if cached else int(payload.get("credits_used") or 1),
        target_domain=clean_target,
        target_found=target_found,
        target_rank=target_rank,
        target_url=target_url,
        results=results,
        people_also_ask=[AgentPaaItem(**p) for p in (payload.get("people_also_ask") or [])],
        related_searches=list(payload.get("related_searches") or []),
        serp_features=serp_features,
        ads_metrics=ads_metrics,
    )


async def build_content_brief(
    session: AsyncSession,
    req: AgentContentBriefRequest,
    *,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Aggregate SERP, brand ranking history, GSC stats, and Ads volume in one call."""
    cfg = settings or get_settings()
    clean_domain = normalize_domain(req.domain)
    clean_kw = req.keyword.strip()
    if not clean_kw:
        raise ValidationError("Anahtar kelime boş olamaz.")

    warnings: list[str] = []

    serp_data: dict[str, Any] | None = None
    if req.include_serp:
        try:
            serp_resp = await run_instant_serp_query(
                session,
                AgentSerpQueryRequest(
                    keyword=clean_kw,
                    target_domain=clean_domain,
                    location=req.location,
                    language=req.language,
                    limit=req.serp_limit,
                    include_metrics=False,
                    force_refresh=req.force_refresh,
                ),
                settings=cfg,
            )
            serp_data = serp_resp.model_dump()
        except Exception as exc:
            warnings.append(f"SERP alınamadı: {exc}")

    brand_history: dict[str, Any] | None = None
    try:
        detail = await rankings_service.get_keyword_detail(session, clean_domain, clean_kw)
        brand_history = {
            "tracked": bool(detail.latest_by_slot or detail.history),
            "latest": [s.model_dump() for s in detail.latest_by_slot],
            "history_tail": [h.model_dump() for h in detail.history[-15:]],
        }
    except Exception as exc:
        warnings.append(f"Marka geçmişi alınamadı: {exc}")

    gsc_data: dict[str, Any] | None = None
    if req.include_gsc:
        try:
            gsc_data = await analytics_service.run_gsc_query(
                session,
                clean_domain,
                AgentGscQueryRequest(
                    days=req.gsc_days,
                    dimensions=["query", "page"],
                    query_contains=clean_kw,
                    limit=20,
                    compare_previous=True,
                    force_refresh=req.force_refresh,
                ),
                settings=cfg,
            )
        except Exception as exc:
            warnings.append(f"GSC alınamadı: {exc}")

    ads_data: dict[str, Any] | None = None
    if req.include_ads:
        try:
            m_res = await analytics_service.run_keyword_metrics_query(
                session,
                AgentKeywordMetricsRequest(
                    keywords=[clean_kw],
                    domain=clean_domain,
                    location=req.location,
                    language=req.language,
                    include_ideas=True,
                    ideas_limit=15,
                    force_refresh=req.force_refresh,
                ),
                settings=cfg,
            )
            ads_data = m_res
        except Exception as exc:
            warnings.append(f"Google Ads metrikleri alınamadı: {exc}")

    return {
        "domain": clean_domain,
        "keyword": clean_kw,
        "location": req.location,
        "language": req.language,
        "serp": serp_data,
        "brand_ranking": brand_history,
        "gsc": gsc_data,
        "google_ads": ads_data,
        "warnings": warnings,
    }
