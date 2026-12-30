"""SQLAlchemy 2.0 ORM models for Crawl4AI Tracker (Single Source of Truth in SQLite)."""

from __future__ import annotations

from sqlalchemy import (
    Boolean,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    domain: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    created_at: Mapped[str | None] = mapped_column(String(32), nullable=True)


class Keyword(Base):
    __tablename__ = "keywords"
    __table_args__ = (UniqueConstraint("domain", "keyword", name="uq_keywords_domain_keyword"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    domain: Mapped[str] = mapped_column(String(255), nullable=False)
    keyword: Mapped[str] = mapped_column(String(512), nullable=False)
    is_excluded: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[str | None] = mapped_column(String(32), nullable=True)


class ScanRun(Base):
    __tablename__ = "scan_runs"
    __table_args__ = (Index("idx_scan_runs_domain", "domain", "scanned_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    domain: Mapped[str] = mapped_column(String(255), nullable=False)
    engine: Mapped[str] = mapped_column(String(64), nullable=False)
    device: Mapped[str] = mapped_column(String(32), nullable=False)
    search_type: Mapped[str] = mapped_column(String(32), default="web", nullable=False)
    location: Mapped[str] = mapped_column(String(16), default="tr", nullable=False)
    language: Mapped[str] = mapped_column(String(16), default="tr", nullable=False)
    max_rank: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    scanned_at: Mapped[str | None] = mapped_column(String(32), nullable=True)


class Ranking(Base):
    __tablename__ = "rankings"
    __table_args__ = (
        Index("idx_rankings_lookup", "domain", "keyword", "engine", "device", "search_type"),
        Index("idx_rankings_scanned_at", "domain", "scanned_at"),
        Index("idx_rankings_run_id", "run_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("scan_runs.id", ondelete="CASCADE"), nullable=True
    )
    domain: Mapped[str] = mapped_column(String(255), nullable=False)
    keyword: Mapped[str] = mapped_column(String(512), nullable=False)
    engine: Mapped[str] = mapped_column(String(64), nullable=False)
    device: Mapped[str] = mapped_column(String(32), nullable=False)
    search_type: Mapped[str] = mapped_column(String(32), default="web", nullable=False)
    found: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    prev_rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_rank: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    change: Mapped[str | None] = mapped_column(String(64), nullable=True)
    url: Mapped[str | None] = mapped_column(Text, nullable=True)
    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    top_competitor_domain: Mapped[str | None] = mapped_column(String(255), nullable=True)
    top_competitor_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    serp_features: Mapped[str | None] = mapped_column(Text, nullable=True)
    top_competitors_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    scanned_at: Mapped[str | None] = mapped_column(String(32), nullable=True)


class Schedule(Base):
    __tablename__ = "schedules"

    domain: Mapped[str] = mapped_column(String(255), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    engine: Mapped[str] = mapped_column(String(64), default="google", nullable=False)
    device: Mapped[str] = mapped_column(String(32), default="desktop", nullable=False)
    location: Mapped[str] = mapped_column(String(16), default="tr", nullable=False)
    language: Mapped[str] = mapped_column(String(16), default="tr", nullable=False)
    search_type: Mapped[str] = mapped_column(String(32), default="web", nullable=False)
    interval_hours: Mapped[int] = mapped_column(Integer, default=24, nullable=False)
    schedule_mode: Mapped[str] = mapped_column(String(32), default="interval", nullable=False)
    run_time: Mapped[str] = mapped_column(String(8), default="03:00", nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), default="Europe/Istanbul", nullable=False)
    weekdays_json: Mapped[str] = mapped_column(String(64), default="[0,1,2,3,4,5,6]", nullable=False)
    window_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    window_start: Mapped[str] = mapped_column(String(8), default="02:00", nullable=False)
    window_end: Mapped[str] = mapped_column(String(8), default="06:00", nullable=False)
    last_run: Mapped[str | None] = mapped_column(String(64), nullable=True)
    next_run: Mapped[str | None] = mapped_column(String(64), nullable=True)
    started_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    claim_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    claimed_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_outcome: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    remaining_keywords_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    resume_context_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[str | None] = mapped_column(String(64), nullable=True)


class IndexNowKey(Base):
    __tablename__ = "indexnow_keys"

    domain: Mapped[str] = mapped_column(String(255), primary_key=True)
    api_key: Mapped[str] = mapped_column(String(128), nullable=False)
    key_location: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str | None] = mapped_column(String(32), nullable=True)
    updated_at: Mapped[str | None] = mapped_column(String(32), nullable=True)


class IndexNowSubmission(Base):
    __tablename__ = "indexnow_submissions"
    __table_args__ = (Index("idx_indexnow_submissions_domain", "domain", "submitted_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    domain: Mapped[str] = mapped_column(String(255), nullable=False)
    sitemap_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    total_urls: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    response_body: Mapped[str | None] = mapped_column(Text, nullable=True)
    submitted_urls: Mapped[str | None] = mapped_column(Text, nullable=True)
    submitted_at: Mapped[str | None] = mapped_column(String(32), nullable=True)


class BacklinkProfile(Base):
    __tablename__ = "backlink_profiles"

    domain: Mapped[str] = mapped_column(String(255), primary_key=True)
    name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    url: Mapped[str | None] = mapped_column(Text, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    long_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    categories: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[str | None] = mapped_column(String(32), nullable=True)


class BacklinkSubmission(Base):
    __tablename__ = "backlink_submissions"
    __table_args__ = (Index("idx_backlink_submissions_domain", "domain", "submitted_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    domain: Mapped[str] = mapped_column(String(255), nullable=False)
    site_name: Mapped[str] = mapped_column(String(255), nullable=False)
    target_url: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    status_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    screenshot_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    response_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    submitted_at: Mapped[str | None] = mapped_column(String(32), nullable=True)


class GoogleApiKey(Base):
    __tablename__ = "google_api_keys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), default="serper", nullable=False)
    api_key: Mapped[str] = mapped_column(String(512), nullable=False)
    cx: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    daily_limit: Mapped[int] = mapped_column(Integer, default=2500, nullable=False)
    usage_today: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_used_date: Mapped[str | None] = mapped_column(String(16), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str | None] = mapped_column(String(32), nullable=True)


class VaultSecret(Base):
    __tablename__ = "vault_secrets"
    __table_args__ = (Index("idx_vault_secrets_provider", "provider"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    encrypted_payload: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False)
    last_verified_at: Mapped[str | None] = mapped_column(String(32), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str | None] = mapped_column(String(32), nullable=True)
    updated_at: Mapped[str | None] = mapped_column(String(32), nullable=True)


class DomainIntegration(Base):
    __tablename__ = "domain_integrations"

    domain: Mapped[str] = mapped_column(String(255), primary_key=True)
    gsc_vault_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("vault_secrets.id", ondelete="SET NULL"), nullable=True
    )
    gsc_site_url: Mapped[str] = mapped_column(Text, default="", nullable=False)
    ga4_vault_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("vault_secrets.id", ondelete="SET NULL"), nullable=True
    )
    ga4_property_id: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    gads_vault_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("vault_secrets.id", ondelete="SET NULL"), nullable=True
    )
    gads_customer_id: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    gads_login_customer_id: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    llm_vault_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("vault_secrets.id", ondelete="SET NULL"), nullable=True
    )
    llm_model: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    updated_at: Mapped[str | None] = mapped_column(String(32), nullable=True)


class KeywordDiscovery(Base):
    __tablename__ = "keyword_discoveries"
    __table_args__ = (
        UniqueConstraint("domain", "keyword", "source", name="uq_kw_discoveries_key"),
        Index("idx_kw_discoveries_domain", "domain", "source", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    domain: Mapped[str] = mapped_column(String(255), nullable=False)
    keyword: Mapped[str] = mapped_column(String(512), nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    metrics_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="candidate", nullable=False)
    discovered_at: Mapped[str | None] = mapped_column(String(32), nullable=True)


class KeywordAdsMetric(Base):
    __tablename__ = "keyword_ads_metrics"
    __table_args__ = (
        UniqueConstraint(
            "domain", "keyword_norm", "location", "language", name="uq_kw_ads_metrics_key"
        ),
        Index("idx_kw_ads_metrics_domain", "domain", "location", "language"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    domain: Mapped[str] = mapped_column(String(255), nullable=False)
    keyword: Mapped[str] = mapped_column(String(512), nullable=False)
    keyword_norm: Mapped[str] = mapped_column(String(512), nullable=False)
    location: Mapped[str] = mapped_column(String(16), default="tr", nullable=False)
    language: Mapped[str] = mapped_column(String(16), default="tr", nullable=False)
    search_volume: Mapped[int | None] = mapped_column(Integer, nullable=True)
    competition: Mapped[str | None] = mapped_column(String(32), nullable=True)
    competition_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cpc_low: Mapped[float | None] = mapped_column(Float, nullable=True)
    cpc_high: Mapped[float | None] = mapped_column(Float, nullable=True)
    fetched_at: Mapped[str | None] = mapped_column(String(32), nullable=True)


class ExternalQueryCache(Base):
    __tablename__ = "external_query_cache"
    __table_args__ = (
        Index("idx_ext_cache_ns_exp", "namespace", "expires_at"),
    )

    cache_key: Mapped[str] = mapped_column(String(128), primary_key=True)
    namespace: Mapped[str] = mapped_column(String(64), nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    expires_at: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)


class AgentGatewayConfig(Base):
    __tablename__ = "agent_gateway_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    write_key_encrypted: Mapped[str] = mapped_column(Text, default="", nullable=False)
    readonly_key_encrypted: Mapped[str] = mapped_column(Text, default="", nullable=False)
    rate_limit_rpm: Mapped[int] = mapped_column(Integer, default=60, nullable=False)
    expensive_rpm: Mapped[int] = mapped_column(Integer, default=15, nullable=False)
    serp_cache_ttl: Mapped[int] = mapped_column(Integer, default=14400, nullable=False)
    analytics_cache_ttl: Mapped[int] = mapped_column(Integer, default=1800, nullable=False)
    updated_at: Mapped[str | None] = mapped_column(String(32), nullable=True)


class BrowserRuntimeConfig(Base):
    __tablename__ = "browser_runtime_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    mode: Mapped[str] = mapped_column(String(32), default="auto", nullable=False)
    browsers_path: Mapped[str] = mapped_column(Text, default="", nullable=False)
    profile_dir: Mapped[str] = mapped_column(Text, default="", nullable=False)
    cdp_url: Mapped[str] = mapped_column(Text, default="", nullable=False)
    updated_at: Mapped[str | None] = mapped_column(String(32), nullable=True)
