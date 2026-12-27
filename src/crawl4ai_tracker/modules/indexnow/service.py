"""IndexNow service layer."""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.domain import normalize_domain
from ...core.exceptions import NotFoundError
from ...core.models import IndexNowKey, IndexNowSubmission
from .client import parse_sitemap_urls, submit_to_indexnow, verify_indexnow_key_on_site
from .schemas import IndexNowKeyOut, IndexNowSubmissionDetail, IndexNowSubmissionSummary


def _now_str() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")


async def get_or_create_key(session: AsyncSession, domain: str) -> IndexNowKeyOut:
    clean = normalize_domain(domain)
    row = await session.get(IndexNowKey, clean)
    if row is None:
        new_key = uuid.uuid4().hex
        now = _now_str()
        row = IndexNowKey(
            domain=clean,
            api_key=new_key,
            key_location=f"https://{clean}/{new_key}.txt",
            created_at=now,
            updated_at=now,
        )
        session.add(row)
        await session.commit()
    return IndexNowKeyOut(
        domain=row.domain,
        api_key=row.api_key,
        key_location=row.key_location or f"https://{clean}/{row.api_key}.txt",
        created_at=row.created_at,
    )


async def save_key(
    session: AsyncSession, domain: str, api_key: str, key_location: str | None
) -> IndexNowKeyOut:
    clean = normalize_domain(domain)
    clean_key = api_key.strip()
    loc = (key_location or "").strip() or f"https://{clean}/{clean_key}.txt"
    now = _now_str()
    row = await session.get(IndexNowKey, clean)
    if row is None:
        row = IndexNowKey(domain=clean, api_key=clean_key, key_location=loc, created_at=now, updated_at=now)
        session.add(row)
    else:
        row.api_key = clean_key
        row.key_location = loc
        row.updated_at = now
    await session.commit()
    return await get_or_create_key(session, clean)


async def verify_key(session: AsyncSession, domain: str) -> dict[str, Any]:
    info = await get_or_create_key(session, domain)
    return await asyncio.to_thread(
        verify_indexnow_key_on_site, domain=info.domain, api_key=info.api_key, key_location=info.key_location
    )


async def parse_sitemap(sitemap_url: str) -> dict[str, Any]:
    urls = await asyncio.to_thread(parse_sitemap_urls, sitemap_url.strip(), 2000)
    return {"success": True, "sitemap_url": sitemap_url.strip(), "total_urls": len(urls), "urls": urls}


async def submit_urls(
    session: AsyncSession, domain: str, urls: list[str], sitemap_url: str = ""
) -> dict[str, Any]:
    info = await get_or_create_key(session, domain)
    res = await asyncio.to_thread(
        submit_to_indexnow,
        domain=info.domain,
        api_key=info.api_key,
        urls=urls,
        key_location=info.key_location,
    )
    row = IndexNowSubmission(
        domain=info.domain,
        sitemap_url=sitemap_url.strip(),
        total_urls=len(urls),
        status_code=res["status_code"],
        status_text=res["status_text"],
        response_body=res["response_body"],
        submitted_urls=json.dumps(urls, ensure_ascii=False),
        submitted_at=_now_str(),
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    res["submission_id"] = row.id
    return res


async def list_history(session: AsyncSession, domain: str, limit: int = 50) -> list[IndexNowSubmissionSummary]:
    clean = normalize_domain(domain)
    rows = (
        await session.execute(
            select(IndexNowSubmission)
            .where(IndexNowSubmission.domain == clean)
            .order_by(IndexNowSubmission.id.desc())
            .limit(limit)
        )
    ).scalars().all()
    return [
        IndexNowSubmissionSummary(
            id=r.id,
            domain=r.domain,
            sitemap_url=r.sitemap_url,
            total_urls=r.total_urls,
            status_code=r.status_code,
            status_text=r.status_text,
            submitted_at=r.submitted_at,
        )
        for r in rows
    ]


async def get_submission_detail(
    session: AsyncSession, domain: str, submission_id: int
) -> IndexNowSubmissionDetail:
    clean = normalize_domain(domain)
    row = (
        await session.execute(
            select(IndexNowSubmission).where(
                IndexNowSubmission.domain == clean, IndexNowSubmission.id == submission_id
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError("IndexNow gönderim kaydı bulunamadı.")
    try:
        urls = json.loads(row.submitted_urls or "[]")
    except Exception:
        urls = []
    return IndexNowSubmissionDetail(
        id=row.id,
        domain=row.domain,
        sitemap_url=row.sitemap_url,
        total_urls=row.total_urls,
        status_code=row.status_code,
        status_text=row.status_text,
        submitted_at=row.submitted_at,
        response_body=row.response_body,
        submitted_urls=urls,
    )


async def delete_submission(session: AsyncSession, domain: str, submission_id: int) -> bool:
    clean = normalize_domain(domain)
    res = await session.execute(
        delete(IndexNowSubmission).where(
            IndexNowSubmission.domain == clean, IndexNowSubmission.id == submission_id
        )
    )
    await session.commit()
    return int(getattr(res, "rowcount", 0) or 0) > 0
