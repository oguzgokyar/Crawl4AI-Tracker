"""FastAPI dependency helpers for database sessions and app state services."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

if TYPE_CHECKING:
    from ..core.database import DatabaseManager
    from ..core.events import EventBus
    from .scanner.orchestrator import ScanOrchestrator
    from .system.updater import UpdateManager


def get_db_manager(request: Request) -> DatabaseManager:
    return request.app.state.db


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    db_mgr: DatabaseManager = request.app.state.db
    async with db_mgr.session_factory() as session:
        yield session


def get_event_bus(request: Request) -> EventBus:
    return request.app.state.events


def get_scanner(request: Request) -> ScanOrchestrator:
    return request.app.state.scanner


def get_updater(request: Request) -> UpdateManager:
    return request.app.state.updater
