"""External Agent Data API (/api/v1/agent/*) with dynamic guide and scope-based auth."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.config import Settings, get_settings
from ...core.domain import normalize_domain
from ..deps import get_db, get_scanner
from ..projects import movers as projects_movers
from ..projects import service as projects_service
from ..projects.schemas import ProjectCreateRequest
from ..rankings import matrix_ads
from ..scanner.orchestrator import ScanOrchestrator
from ..scheduler.schemas import ScheduleUpdate
from . import analytics_service, gateway_service, serp_service
from .schemas import (
    AgentBacklinksActionRequest,
    AgentContentBriefRequest,
    AgentGa4QueryRequest,
    AgentGoogleAdsQueryRequest,
    AgentGscQueryRequest,
    AgentIndexNowActionRequest,
    AgentKeywordMetricsRequest,
    AgentKeywordsActionRequest,
    AgentProjectItem,
    AgentScannerActionRequest,
    AgentSerpQueryRequest,
    AgentSerpQueryResponse,
)
from .security import (
    AgentAuthContext,
    require_agent_expensive,
    require_agent_read,
    require_agent_write,
)

router = APIRouter(prefix="/agent", tags=["agent-api"])


def _get_app_settings(request: Request) -> Settings:
    return getattr(request.app.state, "settings", None) or get_settings()


def _resolve_public_base_url(request: Request) -> str:
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "http").split(",")[0].strip()
    host = (
        request.headers.get("x-forwarded-host")
        or request.headers.get("host")
        or request.url.netloc
        or "localhost:8080"
    ).split(",")[0].strip()
    return f"{proto}://{host}".rstrip("/")


@router.get("/guide", response_class=PlainTextResponse)
async def agent_guide(
    request: Request,
    ctx: AgentAuthContext = Depends(require_agent_read),
) -> str:
    """Dynamic machine-readable guide & MCP config using the live domain/IP of this server."""
    base = _resolve_public_base_url(request)
    return f"""# Crawl4AI Tracker — Agent API & MCP Guide

Base URL: {base}
MCP Streamable HTTP Endpoint: {base}/mcp
Auth Mode (current request): {ctx.auth_mode} (scope={ctx.scope})

## Authentication
Send one of:
- `Authorization: Bearer <SEO_AGENT_API_KEY>` (full read+write)
- `X-API-Key: <SEO_AGENT_API_KEY>`
- Or `SEO_AGENT_READONLY_KEY` for read-only agents.

## MCP Client Config (Copy-Paste)
```json
{{
  "mcpServers": {{
    "crawl4ai-tracker": {{
      "url": "{base}/mcp",
      "headers": {{
        "Authorization": "Bearer YOUR_SEO_AGENT_API_KEY"
      }}
    }}
  }}
}}
```

## Key REST Endpoints
- `GET  {base}/api/v1/agent/projects` — List brands + GSC/GA4/Ads/LLM connection status
- `GET  {base}/api/v1/agent/brands/{{domain}}/summary?period=weekly&engine=google` — Overview + rankings + movers + matrix
- `GET  {base}/api/v1/agent/brands/{{domain}}/keyword?keyword=...` — Keyword history + competitors + Ads volume
- `POST {base}/api/v1/agent/serp/query` — Instant Google SERP (Top results, PAA, related searches, features)
- `POST {base}/api/v1/agent/serp/keyword-metrics` — Google Ads volume/CPC (+ optional ideas)
- `POST {base}/api/v1/agent/content-brief` — One-call SEO content brief bundle (SERP + rank + GSC + Ads)
- `POST {base}/api/v1/agent/integrations/{{domain}}/gsc` — Flexible GSC Search Analytics query
- `POST {base}/api/v1/agent/integrations/{{domain}}/ga4` — GA4 SEO template reports
- `POST {base}/api/v1/agent/integrations/{{domain}}/google-ads` — Google Ads search terms / campaigns / ideas
- `POST {base}/api/v1/agent/brands/{{domain}}/keywords` — Read/save pool & trigger discovery
- `POST {base}/api/v1/agent/scanner` — Scanner status, start/stop scan, list runs
- `GET/PUT {base}/api/v1/agent/schedules` — Read/update schedules
- `POST {base}/api/v1/agent/brands/{{domain}}/indexnow` — IndexNow key, sitemap, submit, history
- `POST {base}/api/v1/agent/backlinks` — Backlink Pilot targets, profile, submit, history
- `GET  {base}/api/v1/agent/system` — System health + Serper API pool quota
"""


@router.get("/system")
async def agent_system_status(
    db: AsyncSession = Depends(get_db),
    _: AgentAuthContext = Depends(require_agent_read),
) -> dict[str, Any]:
    return await gateway_service.get_system_and_quota_status(db)


@router.get("/projects", response_model=list[AgentProjectItem])
async def agent_list_projects(
    db: AsyncSession = Depends(get_db),
    _: AgentAuthContext = Depends(require_agent_read),
) -> list[AgentProjectItem]:
    return await gateway_service.list_agent_projects(db)


@router.post("/projects", status_code=201)
async def agent_create_project(
    body: ProjectCreateRequest,
    db: AsyncSession = Depends(get_db),
    _: AgentAuthContext = Depends(require_agent_write),
) -> dict[str, Any]:
    created = await projects_service.create_project(db, body.domain, body.keywords)
    return created.model_dump()


@router.delete("/projects/{domain}")
async def agent_delete_project(
    domain: str,
    db: AsyncSession = Depends(get_db),
    _: AgentAuthContext = Depends(require_agent_write),
) -> dict[str, bool]:
    await projects_service.delete_project(db, domain)
    return {"success": True}


@router.get("/brands/{domain}/summary")
async def agent_brand_summary(
    domain: str,
    period: str = Query(default="weekly", pattern="^(daily|weekly|monthly)$"),
    engine: str = Query(default="google"),
    device: str = Query(default="all"),
    search_type: str = Query(default="web"),
    include_matrix: bool = Query(default=True),
    limit: int = Query(default=100, ge=1, le=250),
    db: AsyncSession = Depends(get_db),
    _: AgentAuthContext = Depends(require_agent_read),
) -> dict[str, Any]:
    return await gateway_service.get_brand_summary(
        db,
        domain,
        period=period,
        engine=engine,
        device=device,
        search_type=search_type,
        include_matrix=include_matrix,
        limit=limit,
    )


@router.get("/brands/{domain}/movers")
async def agent_brand_movers(
    domain: str,
    period: str = Query(default="weekly", pattern="^(daily|weekly|monthly)$"),
    engine: str = Query(default="all"),
    db: AsyncSession = Depends(get_db),
    _: AgentAuthContext = Depends(require_agent_read),
) -> dict[str, Any]:
    res = await projects_movers.get_project_movers(db, domain, period=period, engine=engine)
    return res.model_dump()


@router.get("/brands/{domain}/keyword")
async def agent_brand_keyword(
    domain: str,
    keyword: str = Query(..., min_length=1),
    db: AsyncSession = Depends(get_db),
    _: AgentAuthContext = Depends(require_agent_read),
) -> dict[str, Any]:
    return await gateway_service.get_brand_keyword_detail(db, domain, keyword)


@router.post("/brands/{domain}/refresh-ads")
async def agent_refresh_brand_ads(
    domain: str,
    location: str = Query(default="tr"),
    language: str = Query(default="tr"),
    db: AsyncSession = Depends(get_db),
    _: AgentAuthContext = Depends(require_agent_write),
    __: AgentAuthContext = Depends(require_agent_expensive),
) -> dict[str, Any]:
    res = await matrix_ads.refresh_matrix_ads_metrics(
        db, domain=domain, location=location, language=language
    )
    return res.model_dump()


@router.post("/serp/query", response_model=AgentSerpQueryResponse)
async def agent_serp_query(
    body: AgentSerpQueryRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    _: AgentAuthContext = Depends(require_agent_expensive),
) -> AgentSerpQueryResponse:
    return await serp_service.run_instant_serp_query(
        db, body, settings=_get_app_settings(request)
    )


@router.post("/serp/keyword-metrics")
async def agent_keyword_metrics(
    body: AgentKeywordMetricsRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    _: AgentAuthContext = Depends(require_agent_expensive),
) -> dict[str, Any]:
    return await analytics_service.run_keyword_metrics_query(
        db, body, settings=_get_app_settings(request)
    )


@router.post("/content-brief")
async def agent_content_brief(
    body: AgentContentBriefRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    _: AgentAuthContext = Depends(require_agent_expensive),
) -> dict[str, Any]:
    return await serp_service.build_content_brief(
        db, body, settings=_get_app_settings(request)
    )


@router.post("/integrations/{domain}/gsc")
async def agent_query_gsc(
    domain: str,
    body: AgentGscQueryRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    _: AgentAuthContext = Depends(require_agent_expensive),
) -> dict[str, Any]:
    return await analytics_service.run_gsc_query(
        db, domain, body, settings=_get_app_settings(request)
    )


@router.post("/integrations/{domain}/ga4")
async def agent_query_ga4(
    domain: str,
    body: AgentGa4QueryRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    _: AgentAuthContext = Depends(require_agent_expensive),
) -> dict[str, Any]:
    return await analytics_service.run_ga4_query(
        db, domain, body, settings=_get_app_settings(request)
    )


@router.post("/integrations/{domain}/google-ads")
async def agent_query_google_ads(
    domain: str,
    body: AgentGoogleAdsQueryRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    _: AgentAuthContext = Depends(require_agent_expensive),
) -> dict[str, Any]:
    return await analytics_service.run_google_ads_query(
        db, domain, body, settings=_get_app_settings(request)
    )


@router.post("/brands/{domain}/keywords")
async def agent_keywords_action(
    domain: str,
    body: AgentKeywordsActionRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    ctx: AgentAuthContext = Depends(require_agent_read),
) -> dict[str, Any]:
    if body.action not in ("get", "list_discoveries") and ctx.scope != "write":
        require_agent_write(request, ctx)
    return await gateway_service.handle_keywords_action(db, domain, body)


@router.post("/scanner")
async def agent_scanner_action(
    body: AgentScannerActionRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    scanner: ScanOrchestrator = Depends(get_scanner),
    ctx: AgentAuthContext = Depends(require_agent_read),
) -> dict[str, Any]:
    if body.action in ("start", "stop") and ctx.scope != "write":
        require_agent_write(request, ctx)
    return await gateway_service.handle_scanner_action(db, scanner, body)


@router.get("/schedules")
async def agent_get_schedules(
    domain: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    _: AgentAuthContext = Depends(require_agent_read),
) -> dict[str, Any]:
    return await gateway_service.handle_schedule_action(db, domain=domain)


@router.put("/schedules/{domain}")
async def agent_update_schedule(
    domain: str,
    body: ScheduleUpdate,
    db: AsyncSession = Depends(get_db),
    _: AgentAuthContext = Depends(require_agent_write),
) -> dict[str, Any]:
    return await gateway_service.handle_schedule_action(
        db, domain=normalize_domain(domain), update_body=body
    )


@router.post("/brands/{domain}/indexnow")
async def agent_indexnow_action(
    domain: str,
    body: AgentIndexNowActionRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    ctx: AgentAuthContext = Depends(require_agent_read),
) -> dict[str, Any]:
    if body.action in ("verify", "submit") and ctx.scope != "write":
        require_agent_write(request, ctx)
    return await gateway_service.handle_indexnow_action(db, domain, body)


@router.post("/backlinks")
async def agent_backlinks_action(
    body: AgentBacklinksActionRequest,
    request: Request,
    domain: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    ctx: AgentAuthContext = Depends(require_agent_read),
) -> dict[str, Any]:
    if body.action in ("save_profile", "submit") and ctx.scope != "write":
        require_agent_write(request, ctx)
    return await gateway_service.handle_backlinks_action(db, domain, body)
