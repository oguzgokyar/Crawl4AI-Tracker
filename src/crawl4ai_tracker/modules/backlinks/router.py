"""Backlink Pilot API routes."""

from __future__ import annotations

import os
from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.exceptions import NotFoundError
from ..deps import get_db
from . import service
from .runner import SCREENSHOTS_DIR
from .schemas import (
    BacklinkProfileOut,
    BacklinkProfileUpdate,
    BacklinkSubmissionOut,
    BacklinkSubmitRequest,
)

router = APIRouter(tags=["backlinks"])


@router.get("/backlinks/targets")
async def list_targets() -> dict[str, Any]:
    return await service.get_targets()


@router.get("/backlinks/screenshots/{filename}")
async def get_screenshot(filename: str) -> FileResponse:
    safe_name = os.path.basename(filename)
    path = os.path.join(SCREENSHOTS_DIR, safe_name)
    if not os.path.isfile(path):
        raise NotFoundError("Ekran görüntüsü bulunamadı.")
    return FileResponse(path, media_type="image/png")


@router.get("/projects/{domain}/backlinks/profile", response_model=BacklinkProfileOut)
async def get_profile(domain: str, db: AsyncSession = Depends(get_db)) -> BacklinkProfileOut:
    return await service.get_or_create_profile(db, domain)


@router.put("/projects/{domain}/backlinks/profile", response_model=BacklinkProfileOut)
async def save_profile(
    domain: str, body: BacklinkProfileUpdate, db: AsyncSession = Depends(get_db)
) -> BacklinkProfileOut:
    return await service.save_profile(db, domain, body)


@router.post("/projects/{domain}/backlinks/submit", response_model=BacklinkSubmissionOut)
async def submit(
    domain: str, body: BacklinkSubmitRequest, db: AsyncSession = Depends(get_db)
) -> BacklinkSubmissionOut:
    return await service.submit_backlink(db, domain, body.site_name, body.target_url)


@router.get("/projects/{domain}/backlinks/history", response_model=list[BacklinkSubmissionOut])
async def history(domain: str, db: AsyncSession = Depends(get_db)) -> list[BacklinkSubmissionOut]:
    return await service.list_history(db, domain)


@router.delete("/projects/{domain}/backlinks/history/{submission_id}")
async def delete_submission(
    domain: str, submission_id: int, db: AsyncSession = Depends(get_db)
) -> dict[str, bool]:
    ok = await service.delete_submission(db, domain, submission_id)
    return {"success": ok}
