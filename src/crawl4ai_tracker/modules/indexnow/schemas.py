"""Pydantic schemas for IndexNow."""

from __future__ import annotations

from pydantic import BaseModel, Field


class IndexNowKeyOut(BaseModel):
    domain: str
    api_key: str
    key_location: str
    created_at: str | None = None


class IndexNowKeySave(BaseModel):
    api_key: str = Field(..., min_length=8)
    key_location: str | None = None


class IndexNowSitemapRequest(BaseModel):
    sitemap_url: str = Field(..., min_length=5)


class IndexNowSubmitRequest(BaseModel):
    sitemap_url: str = ""
    urls: list[str] = Field(..., min_length=1)


class IndexNowSubmissionSummary(BaseModel):
    id: int
    domain: str
    sitemap_url: str | None = None
    total_urls: int = 0
    status_code: int | None = None
    status_text: str | None = None
    submitted_at: str | None = None


class IndexNowSubmissionDetail(IndexNowSubmissionSummary):
    response_body: str | None = None
    submitted_urls: list[str] = Field(default_factory=list)
