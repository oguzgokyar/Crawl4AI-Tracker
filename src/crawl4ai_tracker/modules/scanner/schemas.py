"""Pydantic schemas for Scanner & CAPTCHA gate."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ScanStartRequest(BaseModel):
    domain: str = Field(..., min_length=2)
    engines: list[str] = Field(default_factory=lambda: ["google"])
    devices: list[str] = Field(default_factory=lambda: ["desktop"])
    location: str = "tr"
    language: str = "tr"
    search_type: str = "web"
    limit: int = Field(default=30, ge=1, le=100)
    keywords: list[str] = Field(default_factory=list)


class ScanLogEntry(BaseModel):
    keyword: str
    engine: str
    device: str
    found: bool
    rank: int | None
    max_rank: int
    time: str
    url: str | None = None


class ActiveScanTarget(BaseModel):
    keyword: str
    engine: str
    device: str


class ScanStatusResponse(BaseModel):
    state: str = "idle"  # idle | queued | running | paused_captcha | stopping
    is_scanning: bool = False
    domain: str | None = None
    engines: list[str] = Field(default_factory=list)
    devices: list[str] = Field(default_factory=list)
    search_type: str = "web"
    limit: int = 30
    total_keywords: int = 0
    total_steps: int = 0
    completed_steps: int = 0
    current_keyword: str | None = None
    current_engine: str | None = None
    current_device: str | None = None
    active_targets: list[ActiveScanTarget] = Field(default_factory=list)
    phase_title: str = ""
    started_at: str | None = None
    paused_for_captcha: bool = False
    blocked_keyword: str | None = None
    novnc_url: str = ""
    browser_mode: str = "embedded"
    logs: list[ScanLogEntry] = Field(default_factory=list)


class CaptchaStatusResponse(BaseModel):
    blocked: bool = False
    last_error: str | None = None
    blocked_at: float | None = None
    resolved_at: float | None = None
    last_check: float | None = None
    browser_mode: str = "embedded"
    novnc_url: str = ""
