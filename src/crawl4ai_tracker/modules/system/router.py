"""System metadata, health check, and legacy migration routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.config import get_settings
from ...core.events import EventBus
from ...core.migrate_legacy import migrate_legacy_reports
from ..deps import get_db, get_event_bus
from . import service
from .schemas import SystemHealthResponse, SystemMetaResponse

router = APIRouter(prefix="/system", tags=["system"])


@router.get("/meta", response_model=SystemMetaResponse)
async def system_meta() -> SystemMetaResponse:
    return service.get_system_meta()


@router.get("/health", response_model=SystemHealthResponse)
async def system_health(
    db: AsyncSession = Depends(get_db),
    events: EventBus = Depends(get_event_bus),
) -> SystemHealthResponse:
    return await service.get_system_health(db, active_ws=events.active_connections)


@router.post("/migrate-legacy")
async def run_legacy_migration(db: AsyncSession = Depends(get_db)) -> dict[str, object]:
    stats = await migrate_legacy_reports(db, get_settings().legacy_reports_dir)
    return {"success": True, "imported": stats}
