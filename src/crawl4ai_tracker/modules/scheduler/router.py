"""Scheduler API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ..deps import get_db
from . import service
from .schemas import ScheduleOut, ScheduleUpdate

router = APIRouter(tags=["scheduler"])


@router.get("/schedules", response_model=list[ScheduleOut])
async def list_all_schedules(db: AsyncSession = Depends(get_db)) -> list[ScheduleOut]:
    return await service.list_schedules(db)


@router.get("/projects/{domain}/schedule", response_model=ScheduleOut)
async def get_project_schedule(domain: str, db: AsyncSession = Depends(get_db)) -> ScheduleOut:
    return await service.get_schedule(db, domain)


@router.put("/projects/{domain}/schedule", response_model=ScheduleOut)
async def save_project_schedule(
    domain: str, body: ScheduleUpdate, db: AsyncSession = Depends(get_db)
) -> ScheduleOut:
    return await service.save_schedule(db, domain, body)
