"""Pydantic schemas for Rankings, Keyword Detail, Cross-Engine Matrix, and Scan Runs."""

from __future__ import annotations

from pydantic import BaseModel, Field


class SerpFeaturesOut(BaseModel):
    maps: bool = False
    maps_position: int | None = None
    featured_snippet: bool = False
    images_pack: bool = False
    video_pack: bool = False
    social_profiles: list[str] = Field(default_factory=list)
    ai_overview: bool = False


class CompetitorItem(BaseModel):
    rank: int
    domain: str
    url: str
    title: str = ""


class RankingItem(BaseModel):
    keyword: str
    engine: str
    device: str
    search_type: str
    found: bool
    rank: int | None
    prev_rank: int | None
    delta: int | None = None
    max_rank: int = 30
    change: str = "—"
    url: str | None = None
    title: str | None = None
    top_competitor_domain: str | None = None
    top_competitor_url: str | None = None
    top_competitors: list[CompetitorItem] = Field(default_factory=list)
    serp_features: SerpFeaturesOut = Field(default_factory=SerpFeaturesOut)
    sparkline: list[int | None] = Field(default_factory=list)
    scanned_at: str | None = None
    is_excluded: bool = False


class RankingsResponse(BaseModel):
    domain: str
    engine: str
    search_type: str
    device: str
    last_updated: str | None = None
    total_keywords: int = 0
    ranked_count: int = 0
    top3_count: int = 0
    top10_count: int = 0
    avg_rank: float | None = None
    items: list[RankingItem]


class KeywordHistoryPoint(BaseModel):
    scanned_at: str
    engine: str
    device: str
    search_type: str
    rank: int | None
    url: str | None = None


class KeywordDetailResponse(BaseModel):
    domain: str
    keyword: str
    latest_by_slot: list[RankingItem]
    history: list[KeywordHistoryPoint]


class MatrixCell(BaseModel):
    rank: int | None
    prev_rank: int | None = None
    delta: int | None = None
    url: str | None = None
    scanned_at: str | None = None


class MatrixAdsMetrics(BaseModel):
    search_volume: int | None = None
    competition: str | None = None
    competition_index: int | None = None
    cpc_low: float | None = None
    cpc_high: float | None = None
    fetched_at: str | None = None


class MatrixRow(BaseModel):
    keyword: str
    cells: dict[str, MatrixCell]  # key: "{engine}" (best rank across desktop & mobile)
    ads_metrics: MatrixAdsMetrics | None = None


class MatrixResponse(BaseModel):
    domain: str
    search_type: str
    slots: list[str]
    rows: list[MatrixRow]
    ads_last_updated: str | None = None


class MatrixRefreshAdsRequest(BaseModel):
    location: str = "tr"
    language: str = "tr"


class MatrixRefreshAdsResponse(BaseModel):
    success: bool = True
    domain: str
    total_keywords: int
    matched_count: int
    fetched_at: str


class ScanRunSummary(BaseModel):
    id: int
    domain: str
    engine: str
    device: str
    search_type: str
    location: str
    language: str
    max_rank: int
    scanned_at: str | None
    keyword_count: int = 0
    found_count: int = 0


class ScanRunDetail(BaseModel):
    run: ScanRunSummary
    items: list[RankingItem]
