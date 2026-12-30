"""Unified gateway service exposing all Crawl4AI Tracker modules to REST & MCP agents."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from ...core.domain import normalize_domain
from ...core.exceptions import ValidationError
from ..backlinks import service as backlinks_service
from ..backlinks.schemas import BacklinkProfileUpdate
from ..indexnow import service as indexnow_service
from ..keywords import service as keywords_service
from ..keywords.schemas import (
    DiscoverAdsRequest,
    DiscoverGa4Request,
    DiscoverGscRequest,
    DiscoverLlmRequest,
    ScoreRelevanceRequest,
)
from ..projects import movers as projects_movers
from ..projects import service as projects_service
from ..rankings import matrix_ads
from ..rankings import service as rankings_service
from ..scanner.orchestrator import ScanOrchestrator
from ..scanner.schemas import ScanStartRequest
from ..scheduler import service as scheduler_service
from ..scheduler.schemas import ScheduleUpdate
from ..system import service as system_service
from ..vault import service as vault_service
from .schemas import (
    AgentBacklinksActionRequest,
    AgentIndexNowActionRequest,
    AgentKeywordsActionRequest,
    AgentProjectIntegrationsStatus,
    AgentProjectItem,
    AgentScannerActionRequest,
)


async def list_agent_projects(session: AsyncSession) -> list[AgentProjectItem]:
    projects = await projects_service.list_projects(session)
    out: list[AgentProjectItem] = []
    for p in projects:
        integ = await vault_service.get_domain_integration(session, p.domain)
        out.append(
            AgentProjectItem(
                domain=p.domain,
                keyword_count=p.keywords_count,
                last_scanned_at=p.last_scanned_at,
                avg_rank=p.avg_rank,
                top3_count=p.top3_count,
                top10_count=p.top10_count,
                integrations=AgentProjectIntegrationsStatus(
                    has_gsc=bool(integ.gsc_vault_id and integ.gsc_site_url),
                    gsc_site_url=integ.gsc_site_url,
                    has_ga4=bool(integ.ga4_vault_id and integ.ga4_property_id),
                    ga4_property_id=integ.ga4_property_id,
                    has_google_ads=bool(integ.gads_vault_id and integ.gads_customer_id),
                    gads_customer_id=integ.gads_customer_id,
                    has_llm=bool(integ.llm_vault_id),
                    llm_model=integ.llm_model,
                ),
            )
        )
    return out


async def get_brand_summary(
    session: AsyncSession,
    domain: str,
    *,
    period: str = "weekly",
    engine: str = "google",
    device: str = "all",
    search_type: str = "web",
    include_matrix: bool = True,
    limit: int = 100,
) -> dict[str, Any]:
    clean = normalize_domain(domain)
    overview = await projects_service.get_project_overview(session, clean)
    movers = await projects_movers.get_project_movers(
        session, clean, period=period, engine="all" if engine == "all" else engine
    )
    rankings = await rankings_service.get_latest_rankings(
        session, domain=clean, engine=engine, search_type=search_type, device=device
    )
    integ = await vault_service.get_domain_integration(session, clean)

    result: dict[str, Any] = {
        "domain": clean,
        "overview": overview.model_dump(),
        "movers": movers.model_dump(),
        "rankings": {
            "engine": rankings.engine,
            "device": rankings.device,
            "search_type": rankings.search_type,
            "last_updated": rankings.last_updated,
            "total_keywords": rankings.total_keywords,
            "ranked_count": rankings.ranked_count,
            "top3_count": rankings.top3_count,
            "top10_count": rankings.top10_count,
            "avg_rank": rankings.avg_rank,
            "truncated": len(rankings.items) > limit,
            "items": [it.model_dump() for it in rankings.items[:limit]],
        },
        "integrations": {
            "has_gsc": bool(integ.gsc_vault_id and integ.gsc_site_url),
            "has_ga4": bool(integ.ga4_vault_id and integ.ga4_property_id),
            "has_google_ads": bool(integ.gads_vault_id and integ.gads_customer_id),
            "has_llm": bool(integ.llm_vault_id),
        },
    }
    if include_matrix:
        matrix = await rankings_service.get_cross_engine_matrix(
            session, domain=clean, search_type=search_type
        )
        result["matrix"] = {
            "slots": matrix.slots,
            "ads_last_updated": matrix.ads_last_updated,
            "truncated": len(matrix.rows) > limit,
            "rows": [r.model_dump() for r in matrix.rows[:limit]],
        }
    return result


async def get_brand_keyword_detail(
    session: AsyncSession, domain: str, keyword: str
) -> dict[str, Any]:
    clean = normalize_domain(domain)
    detail = await rankings_service.get_keyword_detail(session, clean, keyword)
    ads_map, _ = await matrix_ads.load_domain_ads_metrics(session, clean)
    ads_metric = ads_map.get(keyword.strip().lower())
    return {
        **detail.model_dump(),
        "ads_metrics": ads_metric.model_dump() if ads_metric else None,
    }


async def handle_keywords_action(
    session: AsyncSession, domain: str, req: AgentKeywordsActionRequest
) -> dict[str, Any]:
    clean = normalize_domain(domain)
    action = req.action
    if action == "get":
        return (await keywords_service.get_keyword_pool(session, clean)).model_dump()
    if action == "save":
        pool = await keywords_service.save_keyword_pool(
            session, clean, keywords=req.keywords, excluded=req.excluded
        )
        return pool.model_dump()
    if action == "list_discoveries":
        items = await keywords_service.list_discoveries(session, clean, source=req.source)
        return {"count": len(items), "items": [i.model_dump() for i in items[: req.limit]]}
    if action == "apply_discoveries":
        if not req.keywords:
            raise ValidationError("apply_discoveries için 'keywords' listesi zorunludur.")
        return await keywords_service.apply_discoveries(session, clean, req.apply_mode, req.keywords)
    if action == "discover_gsc":
        return await keywords_service.run_gsc_discovery(
            session, clean, DiscoverGscRequest(days=req.days, row_limit=req.limit)
        )
    if action == "discover_ga4":
        return await keywords_service.run_ga4_discovery(
            session, clean, DiscoverGa4Request(days=req.days, limit=req.limit)
        )
    if action == "discover_ads":
        return await keywords_service.run_ads_discovery(
            session,
            clean,
            DiscoverAdsRequest(days=min(max(req.days, 7), 90), limit=req.limit, seed_keywords=req.seed_keywords),
        )
    if action == "discover_llm":
        return await keywords_service.run_llm_discovery(
            session, clean, DiscoverLlmRequest(target_count=min(max(req.limit, 5), 100))
        )
    if action == "score_relevance":
        return await keywords_service.run_relevance_scoring(
            session,
            clean,
            ScoreRelevanceRequest(
                source="gsc" if req.source == "all" else req.source,
                business_context=req.business_context,
            ),
        )
    raise ValidationError(f"Desteklenmeyen keywords aksiyonu: {action}")


async def handle_scanner_action(
    session: AsyncSession,
    scanner: ScanOrchestrator | None,
    req: AgentScannerActionRequest,
) -> dict[str, Any]:
    if req.action == "runs":
        if not req.domain:
            raise ValidationError("Geçmiş taramalar için 'domain' zorunludur.")
        runs = await rankings_service.list_scan_runs(session, normalize_domain(req.domain), limit=req.limit)
        return {"runs": [r.model_dump() for r in runs]}
    if scanner is None:
        raise ValidationError(
            "Canlı tarayıcı bu çalışma modunda (stdio) aktif değil; HTTP sunucusu (/mcp veya REST) üzerinden çağırın."
        )
    if req.action == "status":
        return {
            "scanner": scanner.get_status().model_dump(),
            "captcha": scanner.get_captcha_status().model_dump(),
        }
    if req.action == "stop":
        return (await scanner.stop_scan()).model_dump()
    if req.action == "start":
        if not req.domain:
            raise ValidationError("Tarama başlatmak için 'domain' zorunludur.")
        body = ScanStartRequest(
            domain=req.domain,
            engines=req.engines,
            devices=req.devices,
            location=req.location,
            language=req.language,
            search_type=req.search_type,
            limit=req.limit,
            keywords=req.keywords,
        )
        return (await scanner.start_manual_scan(body)).model_dump()
    raise ValidationError(f"Desteklenmeyen scanner aksiyonu: {req.action}")


async def handle_schedule_action(
    session: AsyncSession,
    *,
    domain: str | None = None,
    update_body: ScheduleUpdate | None = None,
) -> dict[str, Any]:
    if update_body is not None:
        if not domain:
            raise ValidationError("Zamanlayıcı güncellemek için 'domain' zorunludur.")
        saved = await scheduler_service.save_schedule(session, normalize_domain(domain), update_body)
        return saved.model_dump()
    if domain:
        return (await scheduler_service.get_schedule(session, normalize_domain(domain))).model_dump()
    rows = await scheduler_service.list_schedules(session)
    return {"schedules": [r.model_dump() for r in rows]}


async def handle_indexnow_action(
    session: AsyncSession, domain: str, req: AgentIndexNowActionRequest
) -> dict[str, Any]:
    clean = normalize_domain(domain)
    if req.action == "status":
        key = await indexnow_service.get_or_create_key(session, clean)
        hist = await indexnow_service.list_history(session, clean)
        return {
            "key_location": key.key_location,
            "has_key": bool(key.api_key),
            "recent_submissions": [h.model_dump() for h in hist[:10]],
        }
    if req.action == "verify":
        return await indexnow_service.verify_key(session, clean)
    if req.action == "parse_sitemap":
        if not req.sitemap_url:
            raise ValidationError("parse_sitemap için 'sitemap_url' zorunludur.")
        return await indexnow_service.parse_sitemap(req.sitemap_url)
    if req.action == "submit":
        return await indexnow_service.submit_urls(session, clean, req.urls, req.sitemap_url or "")
    if req.action == "history":
        hist = await indexnow_service.list_history(session, clean)
        return {"history": [h.model_dump() for h in hist[:30]]}
    raise ValidationError(f"Desteklenmeyen indexnow aksiyonu: {req.action}")


async def handle_backlinks_action(
    session: AsyncSession, domain: str | None, req: AgentBacklinksActionRequest
) -> dict[str, Any]:
    if req.action == "targets":
        return await backlinks_service.get_targets()
    if not domain:
        raise ValidationError(f"'{req.action}' aksiyonu için 'domain' zorunludur.")
    clean = normalize_domain(domain)
    if req.action == "profile":
        return (await backlinks_service.get_or_create_profile(session, clean)).model_dump()
    if req.action == "save_profile":
        body = BacklinkProfileUpdate(
            name=req.name,
            url=req.url,
            description=req.description,
            long_description=req.long_description,
            email=req.email,
            categories=req.categories,
        )
        return (await backlinks_service.save_profile(session, clean, body)).model_dump()
    if req.action == "submit":
        if not req.site_name or not req.target_url:
            raise ValidationError("Backlink gönderimi için 'site_name' ve 'target_url' zorunludur.")
        res = await backlinks_service.submit_backlink(session, clean, req.site_name, req.target_url)
        return res.model_dump()
    if req.action == "history":
        hist = await backlinks_service.list_history(session, clean)
        return {"history": [h.model_dump() for h in hist[:30]]}
    raise ValidationError(f"Desteklenmeyen backlinks aksiyonu: {req.action}")


async def get_system_and_quota_status(session: AsyncSession) -> dict[str, Any]:
    health = await system_service.get_system_health(session, active_ws=0)
    meta = system_service.get_system_meta()
    pool = await vault_service.list_google_api_pool(session)
    return {
        "healthy": health.healthy,
        "version": meta.version,
        "checks": [c.model_dump() for c in health.checks],
        "serper_pool": {
            "active_keys": pool.active_keys,
            "total_capacity": pool.total_capacity,
            "total_used": pool.total_used,
            "total_remaining": pool.total_remaining,
        },
        "supported": {
            "engines": [e["id"] for e in meta.engines],
            "locations": [loc["id"] for loc in meta.locations],
            "languages": [lang["id"] for lang in meta.languages],
            "search_types": [st["id"] for st in meta.search_types],
        },
    }
