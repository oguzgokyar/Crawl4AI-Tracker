"""Pydantic schemas for Backlink Pilot."""

from __future__ import annotations

from pydantic import BaseModel, Field


class BacklinkProfileOut(BaseModel):
    domain: str
    name: str
    url: str
    description: str
    long_description: str
    email: str
    categories: list[str] = Field(default_factory=list)
    updated_at: str | None = None


class BacklinkProfileUpdate(BaseModel):
    name: str = ""
    url: str = ""
    description: str = ""
    long_description: str = ""
    email: str = ""
    categories: list[str] = Field(default_factory=list)


class BacklinkSubmitRequest(BaseModel):
    site_name: str = Field(..., min_length=1)
    target_url: str = Field(..., min_length=5)


class BacklinkSubmissionOut(BaseModel):
    id: int
    domain: str
    site_name: str
    target_url: str
    status: str
    status_text: str | None = None
    screenshot_path: str | None = None
    response_notes: str | None = None
    submitted_at: str | None = None
