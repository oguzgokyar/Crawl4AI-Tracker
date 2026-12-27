"""Pydantic schemas for Schedule management."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ScheduleOut(BaseModel):
    domain: str
    enabled: bool = False
    engine: str = "google"
    device: str = "desktop"
    location: str = "tr"
    language: str = "tr"
    search_type: str = "web"
    interval_hours: int = 24
    schedule_mode: str = "interval"
    run_time: str = "03:00"
    timezone: str = "Europe/Istanbul"
    weekdays: list[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4, 5, 6])
    window_enabled: bool = False
    window_start: str = "02:00"
    window_end: str = "06:00"
    last_run: str | None = None
    next_run: str | None = None
    last_outcome: str | None = None
    last_error: str | None = None
    updated_at: str | None = None


class ScheduleUpdate(BaseModel):
    enabled: bool = False
    engine: str = "google"
    device: str = "desktop"
    location: str = "tr"
    language: str = "tr"
    search_type: str = "web"
    interval_hours: int = Field(default=24, ge=1, le=8760)
    schedule_mode: str = "interval"
    run_time: str = "03:00"
    timezone: str = "Europe/Istanbul"
    weekdays: list[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4, 5, 6])
    window_enabled: bool = False
    window_start: str = "02:00"
    window_end: str = "06:00"
