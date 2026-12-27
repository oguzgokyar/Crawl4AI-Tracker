"""Pydantic schemas for System Meta and Health/Doctor checks."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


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
