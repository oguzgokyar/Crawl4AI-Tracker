"""Projects & Overview API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from ..deps import get_db
from . import movers, service
from .schemas import (
    ProjectCreateRequest,
    ProjectMoversResponse,
    ProjectOverviewResponse,
    ProjectSummary,
)

router = APIRouter(prefix="/projects", tags=["projects"])


@router.get("", response_model=list[ProjectSummary])
async def list_projects(db: AsyncSession = Depends(get_db)) -> list[ProjectSummary]:
    return await service.list_projects(db)


@router.post("", response_model=ProjectSummary, status_code=201)
async def create_project(
    body: ProjectCreateRequest, db: AsyncSession = Depends(get_db)
) -> ProjectSummary:
    return await service.create_project(db, body.domain, body.keywords)


@router.delete("/{domain}")
async def delete_project(domain: str, db: AsyncSession = Depends(get_db)) -> dict[str, bool]:
    await service.delete_project(db, domain)
    return {"success": True}


@router.get("/{domain}/overview", response_model=ProjectOverviewResponse)
async def project_overview(
    domain: str, db: AsyncSession = Depends(get_db)
) -> ProjectOverviewResponse:
    return await service.get_project_overview(db, domain)


@router.get("/{domain}/movers", response_model=ProjectMoversResponse)
async def project_movers(
    domain: str,
    period: str = Query(default="daily", pattern="^(daily|weekly|monthly)$"),
    engine: str = Query(default="all"),
    db: AsyncSession = Depends(get_db),
) -> ProjectMoversResponse:
    return await movers.get_project_movers(db, domain, period=period, engine=engine)
