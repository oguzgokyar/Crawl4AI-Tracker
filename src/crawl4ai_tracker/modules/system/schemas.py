"""Pydantic schemas for System Meta and Health/Doctor checks."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class SystemMetaResponse(BaseModel):
    version: str
    browser_mode: str
    scheduler_active: bool
    novnc_url: str
    engines: list[dict[str, Any]]
    devices: list[dict[str, Any]]
    locations: list[dict[str, Any]]
    languages: list[dict[str, Any]]
    search_types: list[dict[str, Any]]


class HealthCheckItem(BaseModel):
    name: str
    ok: bool
    detail: str


class SystemHealthResponse(BaseModel):
    healthy: bool
    python_version: str
    browser_mode: str
    profile_dir: str
    db_path: str
    active_ws_clients: int
    checks: list[HealthCheckItem]


class UpdateCommitItem(BaseModel):
    sha: str
    message: str
    date: str


class UpdateCheckResponse(BaseModel):
    repo: str
    release_tag: str
    current_version: str
    current_sha: str = ""
    current_short_sha: str = "unknown"
    runtime_source: str = "base"
    supervised: bool = False
    can_rollback: bool = False
    update_available: bool = False
    latest_version: str | None = None
    latest_sha: str | None = None
    latest_short_sha: str | None = None
    latest_built_at: str | None = None
    bundle_size: int = 0
    delivery_mode: str = "release_bundle"
    deps_changed: bool = False
    commits: list[UpdateCommitItem] = Field(default_factory=list)
    checked_at: str
    error: str | None = None


class UpdateStatusResponse(BaseModel):
    state: str = "idle"
    is_updating: bool = False
    step: str = ""
    target_sha: str | None = None
    error: str | None = None
    logs: list[str] = Field(default_factory=list)
