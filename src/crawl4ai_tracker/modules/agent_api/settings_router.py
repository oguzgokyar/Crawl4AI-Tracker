"""Dashboard management endpoints (/api/v1/settings/agent-api*) for MCP & Agent API."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.config import Settings, get_settings
from ..deps import get_db
from . import gateway_service, settings_service
from .router import _resolve_public_base_url
from .security import get_agent_limiter, get_agent_runtime
from .settings_service import AgentKeyRotateRequest, AgentSettingsUpdateRequest

router = APIRouter(prefix="/settings/agent-api", tags=["agent-api"])


def _cfg(request: Request) -> Settings:
    return getattr(request.app.state, "settings", None) or get_settings()


@router.get("")
async def get_agent_api_settings(
    request: Request, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    return await settings_service.get_settings_view(
        db,
        base_url=_resolve_public_base_url(request),
        cfg=_cfg(request),
        runtime=get_agent_runtime(request),
    )


@router.put("")
async def update_agent_api_settings(
    body: AgentSettingsUpdateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    cfg = _cfg(request)
    rt = get_agent_runtime(request)
    limiter = get_agent_limiter(request)
    await settings_service.update_settings(db, body, cfg=cfg, runtime=rt, limiter=limiter)
    return await settings_service.get_settings_view(
        db,
        base_url=_resolve_public_base_url(request),
        cfg=cfg,
        runtime=rt,
    )


@router.post("/keys/rotate")
async def rotate_agent_api_key(
    body: AgentKeyRotateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    cfg = _cfg(request)
    rt = get_agent_runtime(request)
    plain = await settings_service.rotate_api_key(db, body.scope, cfg=cfg, runtime=rt)
    view = await settings_service.get_settings_view(
        db,
        base_url=_resolve_public_base_url(request),
        cfg=cfg,
        runtime=rt,
    )
    return {"success": True, "scope": body.scope, "api_key": plain, "settings": view}


@router.delete("/keys/{scope}")
async def revoke_agent_api_key(
    scope: Literal["write", "read"],
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    cfg = _cfg(request)
    rt = get_agent_runtime(request)
    await settings_service.revoke_api_key(db, scope, cfg=cfg, runtime=rt)
    view = await settings_service.get_settings_view(
        db,
        base_url=_resolve_public_base_url(request),
        cfg=cfg,
        runtime=rt,
    )
    return {"success": True, "scope": scope, "settings": view}


@router.post("/cache/clear")
async def clear_agent_query_cache(db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    deleted = await settings_service.clear_query_cache(db)
    return {"success": True, "deleted": deleted}


@router.post("/test")
async def test_agent_api_self_check(
    request: Request, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    rt = get_agent_runtime(request)
    projects = await gateway_service.list_agent_projects(db)
    sys_status = await gateway_service.get_system_and_quota_status(db)
    mcp_srv = getattr(request.app.state, "mcp_server", None)
    mcp_tools = await mcp_srv.list_tools() if mcp_srv is not None else []
    base = _resolve_public_base_url(request)
    return {
        "success": rt.enabled and sys_status["healthy"],
        "enabled": rt.enabled,
        "mcp_url": f"{base}/mcp",
        "mcp_tools_loaded": len(mcp_tools),
        "projects_count": len(projects),
        "serper_remaining": sys_status["serper_pool"]["total_remaining"],
        "message": (
            f"MCP & Agent API aktif ({len(mcp_tools)} araç, {len(projects)} marka, "
            f"{sys_status['serper_pool']['total_remaining']} Serper kredisi)."
            if rt.enabled
            else "MCP & Agent API şu anda kapalı. Yukarıdan etkinleştirin."
        ),
    }
