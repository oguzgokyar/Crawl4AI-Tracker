"""Pydantic schemas for the External Agent Data API & MCP Gateway."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class AgentProjectIntegrationsStatus(BaseModel):
    has_gsc: bool = False
    gsc_site_url: str = ""
    has_ga4: bool = False
    ga4_property_id: str = ""
    has_google_ads: bool = False
    gads_customer_id: str = ""
    has_llm: bool = False
    llm_model: str = ""


class AgentProjectItem(BaseModel):
    domain: str
    keyword_count: int = 0
    last_scanned_at: str | None = None
    avg_rank: float | None = None
    top3_count: int = 0
    top10_count: int = 0
    integrations: AgentProjectIntegrationsStatus = Field(
        default_factory=AgentProjectIntegrationsStatus
    )


class AgentSerpQueryRequest(BaseModel):
    keyword: str = Field(..., min_length=1, max_length=256)
    target_domain: str | None = None
    location: str = "tr"
    language: str = "tr"
    search_type: Literal["web", "images", "videos", "shopping"] = "web"
    limit: int = Field(default=10, ge=1, le=30)
    include_metrics: bool = False
    force_refresh: bool = False


class AgentSerpOrganicItem(BaseModel):
    rank: int
    title: str
    domain: str
    url: str
    snippet: str = ""


class AgentPaaItem(BaseModel):
    question: str
    snippet: str = ""
    title: str = ""
    link: str = ""


class AgentSerpQueryResponse(BaseModel):
    keyword: str
    location: str
    language: str
    search_type: str
    cached: bool = False
    credits_used: int = 0
    target_domain: str | None = None
    target_found: bool = False
    target_rank: int | None = None
    target_url: str | None = None
    results: list[AgentSerpOrganicItem] = Field(default_factory=list)
    people_also_ask: list[AgentPaaItem] = Field(default_factory=list)
    related_searches: list[str] = Field(default_factory=list)
    serp_features: dict[str, Any] = Field(default_factory=dict)
    ads_metrics: dict[str, Any] | None = None


class AgentKeywordMetricsRequest(BaseModel):
    keywords: list[str] = Field(..., min_length=1, max_length=50)
    domain: str | None = None
    location: str = "tr"
    language: str = "tr"
    include_ideas: bool = False
    ideas_limit: int = Field(default=30, ge=5, le=200)
    force_refresh: bool = False


class AgentContentBriefRequest(BaseModel):
    domain: str = Field(..., min_length=2)
    keyword: str = Field(..., min_length=1, max_length=256)
    location: str = "tr"
    language: str = "tr"
    serp_limit: int = Field(default=10, ge=1, le=20)
    gsc_days: int = Field(default=28, ge=7, le=180)
    include_serp: bool = True
    include_gsc: bool = True
    include_ads: bool = True
    force_refresh: bool = False


class AgentGscQueryRequest(BaseModel):
    days: int = Field(default=28, ge=1, le=480)
    start_date: str | None = None
    end_date: str | None = None
    dimensions: list[str] = Field(default_factory=lambda: ["query"])
    query_contains: str | None = None
    page_contains: str | None = None
    limit: int = Field(default=100, ge=1, le=250)
    compare_previous: bool = False
    force_refresh: bool = False


class AgentGa4QueryRequest(BaseModel):
    report: Literal[
        "overview", "organic_landing_pages", "channels", "site_search", "top_pages"
    ] = "organic_landing_pages"
    days: int = Field(default=28, ge=1, le=365)
    limit: int = Field(default=50, ge=1, le=250)
    force_refresh: bool = False


class AgentGoogleAdsQueryRequest(BaseModel):
    report: Literal["search_terms", "campaigns", "keyword_ideas"] = "search_terms"
    days: int = Field(default=30, ge=7, le=90)
    limit: int = Field(default=100, ge=1, le=250)
    seed_keywords: list[str] = Field(default_factory=list)
    domain_url: str | None = None
    location: str = "tr"
    language: str = "tr"
    force_refresh: bool = False


class AgentKeywordsActionRequest(BaseModel):
    action: Literal[
        "get",
        "save",
        "discover_gsc",
        "discover_ga4",
        "discover_ads",
        "discover_llm",
        "score_relevance",
        "list_discoveries",
        "apply_discoveries",
    ] = "get"
    keywords: list[str] | None = None
    excluded: list[str] | None = None
    apply_mode: Literal["add", "exclude"] = "add"
    source: str = "all"
    days: int = Field(default=28, ge=1, le=365)
    limit: int = Field(default=100, ge=10, le=500)
    seed_keywords: list[str] = Field(default_factory=list)
    business_context: str = ""


class AgentScannerActionRequest(BaseModel):
    action: Literal["status", "start", "stop", "runs"] = "status"
    domain: str | None = None
    engines: list[str] = Field(default_factory=lambda: ["google"])
    devices: list[str] = Field(default_factory=lambda: ["desktop"])
    location: str = "tr"
    language: str = "tr"
    search_type: str = "web"
    limit: int = Field(default=30, ge=1, le=100)
    keywords: list[str] = Field(default_factory=list)


class AgentIndexNowActionRequest(BaseModel):
    action: Literal["status", "verify", "parse_sitemap", "submit", "history"] = "status"
    sitemap_url: str | None = None
    urls: list[str] = Field(default_factory=list)


class AgentBacklinksActionRequest(BaseModel):
    action: Literal["profile", "save_profile", "targets", "submit", "history"] = "profile"
    name: str = ""
    url: str = ""
    description: str = ""
    long_description: str = ""
    email: str = ""
    categories: list[str] = Field(default_factory=list)
    site_name: str | None = None
    target_url: str | None = None
