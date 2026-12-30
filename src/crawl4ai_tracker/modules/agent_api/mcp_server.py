"""FastMCP server exposing all Crawl4AI Tracker SEO capabilities over HTTP (/mcp) and stdio."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Literal

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from ...core.config import Settings, get_settings
from ...core.database import DatabaseManager
from ..projects import movers as projects_movers
from ..projects import service as projects_service
from ..rankings import matrix_ads
from ..scanner.orchestrator import ScanOrchestrator
from ..scheduler.schemas import ScheduleUpdate
from . import analytics_service, gateway_service, serp_service
from .mcp_prompts import MCP_INSTRUCTIONS, register_resources_and_prompts
from .schemas import (
    AgentBacklinksActionRequest,
    AgentContentBriefRequest,
    AgentGa4QueryRequest,
    AgentGoogleAdsQueryRequest,
    AgentGscQueryRequest,
    AgentIndexNowActionRequest,
    AgentKeywordMetricsRequest,
    AgentKeywordsActionRequest,
    AgentScannerActionRequest,
    AgentSerpQueryRequest,
)
from .security import assert_mcp_write_scope


def _build_transport_security(cfg: Settings) -> TransportSecuritySettings:
    hosts = [h.strip() for h in (cfg.agent_allowed_hosts or "").split(",") if h.strip()]
    if hosts:
        return TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=hosts,
        )
    return TransportSecuritySettings(enable_dns_rebinding_protection=False)


def build_mcp_server(
    *,
    db_getter: Callable[[], DatabaseManager],
    scanner_getter: Callable[[], ScanOrchestrator | None],
    settings_getter: Callable[[], Settings] = get_settings,
) -> FastMCP:
    """Create a FastMCP instance wired to the application's DatabaseManager and ScanOrchestrator."""
    cfg = settings_getter()
    mcp = FastMCP(
        name="Crawl4AI Tracker",
        instructions=MCP_INSTRUCTIONS,
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        transport_security=_build_transport_security(cfg),
    )
    register_resources_and_prompts(mcp, db_getter=db_getter)

    @mcp.tool()
    async def manage_projects(
        action: Literal["list", "create", "delete"] = "list",
        domain: str | None = None,
        keywords: list[str] | None = None,
    ) -> dict[str, Any]:
        """List all tracked brand domains (with GSC/GA4/Ads/LLM status), or create/delete a project."""
        async with db_getter().session_factory() as session:
            if action == "list":
                items = await gateway_service.list_agent_projects(session)
                return {"count": len(items), "projects": [i.model_dump() for i in items]}
            assert_mcp_write_scope()
            if not domain:
                raise ValueError("'domain' zorunludur.")
            if action == "create":
                created = await projects_service.create_project(session, domain, keywords or [])
                return created.model_dump()
            await projects_service.delete_project(session, domain)
            return {"success": True, "deleted": domain}

    @mcp.tool()
    async def get_brand_overview(
        domain: str,
        period: Literal["daily", "weekly", "monthly"] = "weekly",
        engine: str = "google",
        include_matrix: bool = False,
        limit: int = 50,
    ) -> dict[str, Any]:
        """Get brand SEO overview KPIs, latest rankings, movers, and optional multi-engine matrix."""
        async with db_getter().session_factory() as session:
            return await gateway_service.get_brand_summary(
                session,
                domain,
                period=period,
                engine=engine,
                include_matrix=include_matrix,
                limit=max(1, min(limit, 250)),
            )

    @mcp.tool()
    async def get_brand_rankings(
        domain: str,
        engine: str = "google",
        device: str = "all",
        search_type: str = "web",
        include_matrix: bool = True,
        limit: int = 100,
    ) -> dict[str, Any]:
        """Get latest tracked keyword rankings and cross-engine matrix (with cached Ads search volume/CPC)."""
        async with db_getter().session_factory() as session:
            summary = await gateway_service.get_brand_summary(
                session,
                domain,
                engine=engine,
                device=device,
                search_type=search_type,
                include_matrix=include_matrix,
                limit=max(1, min(limit, 250)),
            )
            return {
                "domain": summary["domain"],
                "rankings": summary["rankings"],
                "matrix": summary.get("matrix"),
            }

    @mcp.tool()
    async def get_rank_changes(
        domain: str,
        period: Literal["daily", "weekly", "monthly"] = "weekly",
        engine: str = "all",
    ) -> dict[str, Any]:
        """Get keyword ranking gainers and losers for a brand over daily, weekly, or monthly period."""
        async with db_getter().session_factory() as session:
            res = await projects_movers.get_project_movers(
                session, domain, period=period, engine=engine
            )
            return res.model_dump()

    @mcp.tool()
    async def get_keyword_history(domain: str, keyword: str) -> dict[str, Any]:
        """Get historical rank timeline, SERP features, competitors, and Ads volume for one tracked keyword."""
        async with db_getter().session_factory() as session:
            return await gateway_service.get_brand_keyword_detail(session, domain, keyword)

    @mcp.tool()
    async def serp_lookup(
        keyword: str,
        target_domain: str | None = None,
        location: str = "tr",
        language: str = "tr",
        search_type: Literal["web", "images", "videos", "shopping"] = "web",
        limit: int = 10,
        include_metrics: bool = False,
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        """Run an instant Google SERP lookup (top results, snippets, People Also Ask, related searches, features, optional Ads volume)."""
        async with db_getter().session_factory() as session:
            res = await serp_service.run_instant_serp_query(
                session,
                AgentSerpQueryRequest(
                    keyword=keyword,
                    target_domain=target_domain,
                    location=location,
                    language=language,
                    search_type=search_type,
                    limit=max(1, min(limit, 30)),
                    include_metrics=include_metrics,
                    force_refresh=force_refresh,
                ),
                settings=settings_getter(),
            )
            return res.model_dump()

    @mcp.tool()
    async def get_keyword_metrics(
        keywords: list[str],
        domain: str | None = None,
        location: str = "tr",
        language: str = "tr",
        include_ideas: bool = False,
        ideas_limit: int = 30,
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        """Fetch Google Ads monthly search volume, competition, CPC bids, and optional keyword ideas."""
        async with db_getter().session_factory() as session:
            return await analytics_service.run_keyword_metrics_query(
                session,
                AgentKeywordMetricsRequest(
                    keywords=keywords[:50],
                    domain=domain,
                    location=location,
                    language=language,
                    include_ideas=include_ideas,
                    ideas_limit=max(5, min(ideas_limit, 200)),
                    force_refresh=force_refresh,
                ),
                settings=settings_getter(),
            )

    @mcp.tool()
    async def get_content_brief_data(
        domain: str,
        keyword: str,
        location: str = "tr",
        language: str = "tr",
        serp_limit: int = 10,
        gsc_days: int = 28,
        include_serp: bool = True,
        include_gsc: bool = True,
        include_ads: bool = True,
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        """One-call SEO content brief bundle: live SERP + PAA + related searches + brand rank history + GSC + Ads metrics."""
        async with db_getter().session_factory() as session:
            return await serp_service.build_content_brief(
                session,
                AgentContentBriefRequest(
                    domain=domain,
                    keyword=keyword,
                    location=location,
                    language=language,
                    serp_limit=max(1, min(serp_limit, 20)),
                    gsc_days=max(7, min(gsc_days, 180)),
                    include_serp=include_serp,
                    include_gsc=include_gsc,
                    include_ads=include_ads,
                    force_refresh=force_refresh,
                ),
                settings=settings_getter(),
            )

    @mcp.tool()
    async def query_gsc(
        domain: str,
        days: int = 28,
        dimensions: list[str] | None = None,
        query_contains: str | None = None,
        page_contains: str | None = None,
        limit: int = 100,
        compare_previous: bool = False,
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        """Query Google Search Console analytics (clicks, impressions, CTR, position) via the domain's linked Vault integration."""
        async with db_getter().session_factory() as session:
            return await analytics_service.run_gsc_query(
                session,
                domain,
                AgentGscQueryRequest(
                    days=max(1, min(days, 480)),
                    dimensions=dimensions or ["query"],
                    query_contains=query_contains,
                    page_contains=page_contains,
                    limit=max(1, min(limit, 250)),
                    compare_previous=compare_previous,
                    force_refresh=force_refresh,
                ),
                settings=settings_getter(),
            )

    @mcp.tool()
    async def query_ga4(
        domain: str,
        report: Literal[
            "overview", "organic_landing_pages", "channels", "site_search", "top_pages"
        ] = "organic_landing_pages",
        days: int = 28,
        limit: int = 50,
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        """Query read-only Google Analytics 4 SEO reports via the domain's linked Vault integration."""
        async with db_getter().session_factory() as session:
            return await analytics_service.run_ga4_query(
                session,
                domain,
                AgentGa4QueryRequest(
                    report=report,
                    days=max(1, min(days, 365)),
                    limit=max(1, min(limit, 250)),
                    force_refresh=force_refresh,
                ),
                settings=settings_getter(),
            )

    @mcp.tool()
    async def query_google_ads(
        domain: str,
        report: Literal["search_terms", "campaigns", "keyword_ideas"] = "search_terms",
        days: int = 30,
        limit: int = 100,
        seed_keywords: list[str] | None = None,
        location: str = "tr",
        language: str = "tr",
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        """Query read-only Google Ads reports (search_terms, campaigns, or keyword_ideas) for a brand."""
        async with db_getter().session_factory() as session:
            return await analytics_service.run_google_ads_query(
                session,
                domain,
                AgentGoogleAdsQueryRequest(
                    report=report,
                    days=max(7, min(days, 90)),
                    limit=max(1, min(limit, 250)),
                    seed_keywords=seed_keywords or [],
                    location=location,
                    language=language,
                    force_refresh=force_refresh,
                ),
                settings=settings_getter(),
            )

    @mcp.tool()
    async def manage_keywords(
        domain: str,
        action: Literal[
            "get",
            "save",
            "discover_gsc",
            "discover_ga4",
            "discover_ads",
            "discover_llm",
            "score_relevance",
            "list_discoveries",
            "apply_discoveries",
            "refresh_matrix_ads",
        ] = "get",
        keywords: list[str] | None = None,
        excluded: list[str] | None = None,
        apply_mode: Literal["add", "exclude"] = "add",
        source: str = "all",
        days: int = 28,
        limit: int = 100,
        business_context: str = "",
    ) -> dict[str, Any]:
        """Read/update tracked keyword pool, run multi-source keyword discovery, score relevance, or refresh Ads metrics."""
        if action not in ("get", "list_discoveries"):
            assert_mcp_write_scope()
        async with db_getter().session_factory() as session:
            if action == "refresh_matrix_ads":
                res = await matrix_ads.refresh_matrix_ads_metrics(session, domain=domain)
                return res.model_dump()
            return await gateway_service.handle_keywords_action(
                session,
                domain,
                AgentKeywordsActionRequest(
                    action=action,
                    keywords=keywords,
                    excluded=excluded,
                    apply_mode=apply_mode,
                    source=source,
                    days=days,
                    limit=limit,
                    business_context=business_context,
                ),
            )

    @mcp.tool()
    async def manage_scanner(
        action: Literal["status", "start", "stop", "runs"] = "status",
        domain: str | None = None,
        engines: list[str] | None = None,
        devices: list[str] | None = None,
        location: str = "tr",
        language: str = "tr",
        search_type: str = "web",
        limit: int = 30,
        keywords: list[str] | None = None,
    ) -> dict[str, Any]:
        """Check live rank scanner & CAPTCHA status, list past scan runs, or start/stop a rank scan."""
        if action in ("start", "stop"):
            assert_mcp_write_scope()
        async with db_getter().session_factory() as session:
            return await gateway_service.handle_scanner_action(
                session,
                scanner_getter(),
                AgentScannerActionRequest(
                    action=action,
                    domain=domain,
                    engines=engines or ["google"],
                    devices=devices or ["desktop"],
                    location=location,
                    language=language,
                    search_type=search_type,
                    limit=limit,
                    keywords=keywords or [],
                ),
            )

    @mcp.tool()
    async def manage_scheduler(
        action: Literal["list", "get", "update"] = "list",
        domain: str | None = None,
        enabled: bool = False,
        engine: str = "google",
        device: str = "desktop",
        location: str = "tr",
        language: str = "tr",
        schedule_mode: str = "interval",
        interval_hours: int = 24,
        run_time: str = "03:00",
        timezone: str = "Europe/Istanbul",
    ) -> dict[str, Any]:
        """List, inspect, or update timezone-aware rank scan schedules."""
        async with db_getter().session_factory() as session:
            if action == "update":
                assert_mcp_write_scope()
                return await gateway_service.handle_schedule_action(
                    session,
                    domain=domain,
                    update_body=ScheduleUpdate(
                        enabled=enabled,
                        engine=engine,
                        device=device,
                        location=location,
                        language=language,
                        schedule_mode=schedule_mode,
                        interval_hours=interval_hours,
                        run_time=run_time,
                        timezone=timezone,
                    ),
                )
            return await gateway_service.handle_schedule_action(
                session, domain=domain if action == "get" else None
            )

    @mcp.tool()
    async def manage_indexnow(
        domain: str,
        action: Literal["status", "verify", "parse_sitemap", "submit", "history"] = "status",
        sitemap_url: str | None = None,
        urls: list[str] | None = None,
    ) -> dict[str, Any]:
        """Manage IndexNow key verification, sitemap URL parsing, instant URL submission, and history."""
        if action in ("verify", "submit"):
            assert_mcp_write_scope()
        async with db_getter().session_factory() as session:
            return await gateway_service.handle_indexnow_action(
                session,
                domain,
                AgentIndexNowActionRequest(
                    action=action,
                    sitemap_url=sitemap_url,
                    urls=urls or [],
                ),
            )

    @mcp.tool()
    async def manage_backlinks_and_system(
        action: Literal[
            "system_status",
            "backlink_targets",
            "backlink_profile",
            "backlink_save_profile",
            "backlink_submit",
            "backlink_history",
        ] = "system_status",
        domain: str | None = None,
        name: str = "",
        url: str = "",
        description: str = "",
        email: str = "",
        site_name: str | None = None,
        target_url: str | None = None,
    ) -> dict[str, Any]:
        """Check system health & Serper API pool quota, or manage Backlink Pilot profile, catalog, and submissions."""
        async with db_getter().session_factory() as session:
            if action == "system_status":
                return await gateway_service.get_system_and_quota_status(session)
            mapped: dict[str, Literal["profile", "save_profile", "targets", "submit", "history"]] = {
                "backlink_targets": "targets",
                "backlink_profile": "profile",
                "backlink_save_profile": "save_profile",
                "backlink_submit": "submit",
                "backlink_history": "history",
            }
            sub_action = mapped[action]
            if sub_action in ("save_profile", "submit"):
                assert_mcp_write_scope()
            return await gateway_service.handle_backlinks_action(
                session,
                domain,
                AgentBacklinksActionRequest(
                    action=sub_action,
                    name=name,
                    url=url,
                    description=description,
                    email=email,
                    site_name=site_name,
                    target_url=target_url,
                ),
            )

    return mcp


def run_stdio_mcp(*, database_url: str | None = None) -> None:
    """Run Crawl4AI Tracker MCP server over stdio for local Claude Desktop / Cursor / CLI agents."""
    import asyncio

    cfg = get_settings()
    db = DatabaseManager(database_url=database_url or cfg.resolved_database_url())

    async def _init() -> None:
        await db.init_schema()

    asyncio.run(_init())
    server = build_mcp_server(
        db_getter=lambda: db,
        scanner_getter=lambda: None,
        settings_getter=lambda: cfg,
    )
    server.run(transport="stdio")
