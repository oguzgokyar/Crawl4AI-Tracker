"""Pydantic schemas for Keyword Pool & Multi-Source Discovery."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class KeywordPoolOut(BaseModel):
    domain: str
    keywords: list[str]
    excluded: list[str]


class KeywordPoolUpdate(BaseModel):
    keywords: list[str] | None = None
    excluded: list[str] | None = None


class KeywordDiscoveryItem(BaseModel):
    id: int
    domain: str
    keyword: str
    source: str
    metrics: dict[str, Any] = Field(default_factory=dict)
    status: str = "candidate"
    discovered_at: str | None = None
    in_active: bool = False
    in_excluded: bool = False
    pool_state: str = "new"


class DiscoverGscRequest(BaseModel):
    vault_id: int | None = None
    site_url: str | None = None
    days: int = Field(default=28, ge=1, le=480)
    row_limit: int = Field(default=500, ge=10, le=5000)
    min_impressions: int = Field(default=1, ge=0)
    filter_mode: str = "all"


class DiscoverGa4Request(BaseModel):
    vault_id: int | None = None
    property_id: str | None = None
    days: int = Field(default=28, ge=1, le=365)
    limit: int = Field(default=250, ge=10, le=1000)


class DiscoverAdsRequest(BaseModel):
    vault_id: int | None = None
    customer_id: str | None = None
    login_customer_id: str | None = None
    mode: str = "ideas"  # ideas | search_terms
    days: int = Field(default=30, ge=7, le=90)
    limit: int = Field(default=200, ge=10, le=1000)
    domain_url: str | None = None
    seed_keywords: list[str] = Field(default_factory=list)
    location: str = "tr"
    language: str = "tr"


class DiscoverLlmRequest(BaseModel):
    vault_id: int | None = None
    model: str | None = None
    max_pages: int = Field(default=15, ge=1, le=30)
    sitemap_url: str | None = None
    priority_paths: list[str] = Field(default_factory=list)
    language: str = "tr"
    target_count: int = Field(default=30, ge=5, le=100)
    extra_instructions: str = ""


class DiscoveryApplyRequest(BaseModel):
    action: str = Field(..., pattern="^(add|exclude)$")
    keywords: list[str] = Field(..., min_length=1)


class ScoreRelevanceRequest(BaseModel):
    source: str = "gsc"
    vault_id: int | None = None
    model: str | None = None
    business_context: str = ""
    only_unscored: bool = False
    batch_size: int = Field(default=50, ge=10, le=100)
