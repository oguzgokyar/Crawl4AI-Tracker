"""Rankings, matrix, scan run history, and export API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from ..deps import get_db
from . import matrix_ads, service
from .schemas import (
    KeywordDetailResponse,
    MatrixRefreshAdsRequest,
    MatrixRefreshAdsResponse,
    MatrixResponse,
    RankingsResponse,
    ScanRunDetail,
    ScanRunSummary,
)

router = APIRouter(prefix="/projects/{domain}", tags=["rankings"])


@router.get("/rankings", response_model=RankingsResponse)
async def get_rankings(
    domain: str,
    engine: str = Query(default="google"),
    search_type: str = Query(default="web"),
    device: str = Query(default="all"),
    db: AsyncSession = Depends(get_db),
) -> RankingsResponse:
    return await service.get_latest_rankings(
        db, domain=domain, engine=engine, search_type=search_type, device=device
    )


@router.get("/rankings/keyword", response_model=KeywordDetailResponse)
async def get_keyword_detail(
    domain: str,
    keyword: str = Query(..., min_length=1),
    db: AsyncSession = Depends(get_db),
) -> KeywordDetailResponse:
    return await service.get_keyword_detail(db, domain=domain, keyword=keyword)


@router.get("/matrix", response_model=MatrixResponse)
async def get_matrix(
    domain: str,
    search_type: str = Query(default="web"),
    db: AsyncSession = Depends(get_db),
) -> MatrixResponse:
    return await service.get_cross_engine_matrix(db, domain=domain, search_type=search_type)


@router.post("/matrix/refresh-ads", response_model=MatrixRefreshAdsResponse)
async def refresh_matrix_ads(
    domain: str,
    body: MatrixRefreshAdsRequest | None = None,
    db: AsyncSession = Depends(get_db),
) -> MatrixRefreshAdsResponse:
    req = body or MatrixRefreshAdsRequest()
    return await matrix_ads.refresh_matrix_ads_metrics(
        db, domain=domain, location=req.location, language=req.language
    )


@router.get("/runs", response_model=list[ScanRunSummary])
async def list_runs(
    domain: str,
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
) -> list[ScanRunSummary]:
    return await service.list_scan_runs(db, domain=domain, limit=limit)


@router.get("/runs/{run_id}", response_model=ScanRunDetail)
async def get_run_detail(
    domain: str,
    run_id: int,
    db: AsyncSession = Depends(get_db),
) -> ScanRunDetail:
    return await service.get_scan_run_detail(db, domain=domain, run_id=run_id)


@router.delete("/runs/{run_id}")
async def delete_run(
    domain: str,
    run_id: int,
    db: AsyncSession = Depends(get_db),
) -> dict[str, bool]:
    deleted = await service.delete_scan_run(db, domain=domain, run_id=run_id)
    return {"success": deleted}


@router.get("/export/csv")
async def export_csv(
    domain: str,
    engine: str = Query(default="google"),
    search_type: str = Query(default="web"),
    db: AsyncSession = Depends(get_db),
) -> Response:
    content = await service.export_rankings_csv(db, domain=domain, engine=engine, search_type=search_type)
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{domain}_{engine}_rankings.csv"'},
    )


@router.get("/export/md")
async def export_md(
    domain: str,
    engine: str = Query(default="google"),
    search_type: str = Query(default="web"),
    db: AsyncSession = Depends(get_db),
) -> Response:
    content = await service.export_rankings_md(db, domain=domain, engine=engine, search_type=search_type)
    return Response(
        content=content,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{domain}_{engine}_rankings.md"'},
    )
