"""IndexNow API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ..deps import get_db
from . import service
from .schemas import (
    IndexNowKeyOut,
    IndexNowKeySave,
    IndexNowSitemapRequest,
    IndexNowSubmissionDetail,
    IndexNowSubmissionSummary,
    IndexNowSubmitRequest,
)

router = APIRouter(prefix="/projects/{domain}/indexnow", tags=["indexnow"])


@router.get("/key", response_model=IndexNowKeyOut)
async def get_key(domain: str, db: AsyncSession = Depends(get_db)) -> IndexNowKeyOut:
    return await service.get_or_create_key(db, domain)


@router.put("/key", response_model=IndexNowKeyOut)
async def save_key(
    domain: str, body: IndexNowKeySave, db: AsyncSession = Depends(get_db)
) -> IndexNowKeyOut:
    return await service.save_key(db, domain, body.api_key, body.key_location)


@router.post("/verify")
async def verify_key(domain: str, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    return await service.verify_key(db, domain)


@router.post("/sitemap")
async def parse_sitemap(domain: str, body: IndexNowSitemapRequest) -> dict[str, Any]:
    return await service.parse_sitemap(body.sitemap_url)


@router.post("/submit")
async def submit(
    domain: str, body: IndexNowSubmitRequest, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    return await service.submit_urls(db, domain, body.urls, body.sitemap_url)


@router.get("/history", response_model=list[IndexNowSubmissionSummary])
async def history(domain: str, db: AsyncSession = Depends(get_db)) -> list[IndexNowSubmissionSummary]:
    return await service.list_history(db, domain)


@router.get("/history/{submission_id}", response_model=IndexNowSubmissionDetail)
async def submission_detail(
    domain: str, submission_id: int, db: AsyncSession = Depends(get_db)
) -> IndexNowSubmissionDetail:
    return await service.get_submission_detail(db, domain, submission_id)


@router.delete("/history/{submission_id}")
async def delete_submission(
    domain: str, submission_id: int, db: AsyncSession = Depends(get_db)
) -> dict[str, bool]:
    ok = await service.delete_submission(db, domain, submission_id)
    return {"success": ok}
