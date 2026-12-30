"""Pydantic schemas for the Projects & Overview module."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ProjectCreateRequest(BaseModel):
    domain: str = Field(..., min_length=2, max_length=255)
    keywords: list[str] = Field(default_factory=list)


class ProjectSummary(BaseModel):
    domain: str
    keywords_count: int = 0
    excluded_count: int = 0
    ranked_count: int = 0
    top3_count: int = 0
    top10_count: int = 0
    avg_rank: float | None = None
    visibility_score: float = 0.0
    last_scanned_at: str | None = None
    created_at: str | None = None


class RankMoverItem(BaseModel):
    keyword: str
    engine: str
    device: str
    rank: int | None
    prev_rank: int | None
    delta: int
    url: str | None = None
    scanned_at: str | None = None
    prev_scanned_at: str | None = None


class ProjectMoversResponse(BaseModel):
    domain: str
    period: str = "daily"
    engine: str = "all"
    anchor_date: str | None = None
    total_gainers: int = 0
    total_losers: int = 0
    gainers: list[RankMoverItem] = Field(default_factory=list)
    losers: list[RankMoverItem] = Field(default_factory=list)


class TrendPoint(BaseModel):
    date: str
    avg_rank: float | None
    visibility: float
    ranked_count: int
    top10_count: int


class EngineBreakdownItem(BaseModel):
    engine: str
    total_keywords: int
    ranked_count: int
    top3_count: int
    top10_count: int
    avg_rank: float | None


class ProjectOverviewResponse(BaseModel):
    project: ProjectSummary
    trend: list[TrendPoint]
    gainers: list[RankMoverItem]
    losers: list[RankMoverItem]
    engines: list[EngineBreakdownItem]
    schedule_enabled: bool = False
    next_scheduled_run: str | None = None
    api_pool_remaining: int = 0
    api_pool_capacity: int = 0
