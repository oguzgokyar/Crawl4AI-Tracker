"""Keyword Pool & Multi-Source Discovery API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from ..deps import get_db
from . import service
from .schemas import (
    DiscoverAdsRequest,
    DiscoverGa4Request,
    DiscoverGscRequest,
    DiscoverLlmRequest,
    DiscoveryApplyRequest,
    KeywordDiscoveryItem,
    KeywordPoolOut,
    KeywordPoolUpdate,
    ScoreRelevanceRequest,
)

router = APIRouter(prefix="/projects/{domain}/keywords", tags=["keywords"])


@router.get("", response_model=KeywordPoolOut)
async def get_keywords(domain: str, db: AsyncSession = Depends(get_db)) -> KeywordPoolOut:
    return await service.get_keyword_pool(db, domain)


@router.put("", response_model=KeywordPoolOut)
async def save_keywords(
    domain: str, body: KeywordPoolUpdate, db: AsyncSession = Depends(get_db)
) -> KeywordPoolOut:
    return await service.save_keyword_pool(
        db, domain, keywords=body.keywords, excluded=body.excluded
    )


@router.get("/discoveries", response_model=list[KeywordDiscoveryItem])
async def list_discoveries(
    domain: str,
    source: str = Query(default="all"),
    status: str = Query(default="all"),
    db: AsyncSession = Depends(get_db),
) -> list[KeywordDiscoveryItem]:
    return await service.list_discoveries(db, domain, source=source, status=status)


@router.delete("/discoveries")
async def clear_discoveries(
    domain: str,
    source: str = Query(default="all"),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    deleted = await service.clear_discoveries(db, domain, source=source)
    return {"success": True, "deleted": deleted}


@router.post("/discover/gsc")
async def discover_gsc(
    domain: str, body: DiscoverGscRequest, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    return await service.run_gsc_discovery(db, domain, body)


@router.post("/discover/ga4")
async def discover_ga4(
    domain: str, body: DiscoverGa4Request, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    return await service.run_ga4_discovery(db, domain, body)


@router.post("/discover/google-ads")
async def discover_ads(
    domain: str, body: DiscoverAdsRequest, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    return await service.run_ads_discovery(db, domain, body)


@router.post("/discover/llm")
async def discover_llm(
    domain: str, body: DiscoverLlmRequest, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    return await service.run_llm_discovery(db, domain, body)


@router.post("/discover/score-relevance")
async def score_relevance(
    domain: str, body: ScoreRelevanceRequest, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    return await service.run_relevance_scoring(db, domain, body)


@router.post("/discover/apply")
async def apply_discoveries(
    domain: str, body: DiscoveryApplyRequest, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    return await service.apply_discoveries(db, domain, body.action, body.keywords)
