"""System metadata, health check, and legacy migration routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.config import get_settings
from ...core.database import DatabaseManager
from ...core.events import EventBus
from ...core.migrate_legacy import migrate_legacy_reports
from ..agent_api.security import get_agent_limiter, get_agent_runtime
from ..deps import get_db, get_db_manager, get_event_bus, get_scanner, get_updater
from ..scanner.orchestrator import ScanOrchestrator
from . import backup, browser_settings, service
from .schemas import (
    BrowserSettingsOut,
    BrowserSettingsUpdate,
    BrowserTestResponse,
    SystemHealthResponse,
    SystemMetaResponse,
    UpdateCheckResponse,
    UpdateStatusResponse,
)
from .updater import UpdateManager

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


@router.get("/browser", response_model=BrowserSettingsOut)
async def get_browser_config(db: AsyncSession = Depends(get_db)) -> BrowserSettingsOut:
    return await browser_settings.get_browser_settings(db)


@router.put("/browser", response_model=BrowserSettingsOut)
async def update_browser_config(
    body: BrowserSettingsUpdate,
    db: AsyncSession = Depends(get_db),
    scanner: ScanOrchestrator = Depends(get_scanner),
) -> BrowserSettingsOut:
    return await browser_settings.save_browser_settings(db, body, scanner_busy=scanner.is_busy)


@router.post("/browser/test", response_model=BrowserTestResponse)
async def test_browser_config(
    db: AsyncSession = Depends(get_db),
    scanner: ScanOrchestrator = Depends(get_scanner),
) -> BrowserTestResponse:
    return await browser_settings.test_browser_runtime(db, scanner_busy=scanner.is_busy)


@router.get("/update/check", response_model=UpdateCheckResponse)
async def check_update(
    force: bool = Query(default=False),
    updater: UpdateManager = Depends(get_updater),
) -> UpdateCheckResponse:
    return await updater.check_for_update(force=force)


@router.get("/update/status", response_model=UpdateStatusResponse)
async def update_status(
    updater: UpdateManager = Depends(get_updater),
) -> UpdateStatusResponse:
    return updater.get_status()


@router.post("/update/apply", response_model=UpdateStatusResponse)
async def apply_update(
    updater: UpdateManager = Depends(get_updater),
    scanner: ScanOrchestrator = Depends(get_scanner),
) -> UpdateStatusResponse:
    return await updater.apply_update(scanner_busy=scanner.is_busy)


@router.post("/update/rollback", response_model=UpdateStatusResponse)
async def rollback_update(
    updater: UpdateManager = Depends(get_updater),
    scanner: ScanOrchestrator = Depends(get_scanner),
) -> UpdateStatusResponse:
    return await updater.rollback(scanner_busy=scanner.is_busy)


@router.get("/backup/export")
async def export_backup(
    include_vault_key: bool = Query(default=True),
    db_mgr: DatabaseManager = Depends(get_db_manager),
) -> Response:
    payload, filename = await backup.export_backup_zip(
        db_mgr, include_vault_key=include_vault_key
    )
    return Response(
        content=payload,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/backup/import")
async def import_backup(
    request: Request,
    file: UploadFile = File(...),
    db_mgr: DatabaseManager = Depends(get_db_manager),
    scanner: ScanOrchestrator = Depends(get_scanner),
) -> dict[str, Any]:
    raw = await file.read()
    return await backup.import_backup_zip(
        db_mgr,
        raw,
        scanner_busy=scanner.is_busy,
        settings=getattr(request.app.state, "settings", None) or get_settings(),
        runtime=get_agent_runtime(request),
        limiter=get_agent_limiter(request),
    )
