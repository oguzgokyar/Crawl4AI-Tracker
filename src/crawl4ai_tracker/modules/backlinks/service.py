"""Backlink Pilot service layer."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.domain import normalize_domain
from ...core.models import BacklinkProfile, BacklinkSubmission
from .runner import execute_single_submission, load_targets_catalog
from .schemas import BacklinkProfileOut, BacklinkProfileUpdate, BacklinkSubmissionOut


def _now_str() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")


async def get_or_create_profile(session: AsyncSession, domain: str) -> BacklinkProfileOut:
    clean = normalize_domain(domain)
    row = await session.get(BacklinkProfile, clean)
    if row is None:
        name = clean.split(".")[0].capitalize()
        cats = ["business", "services", "corporate"]
        row = BacklinkProfile(
            domain=clean,
            name=name,
            url=f"https://{clean}",
            description=f"{name} resmi web sitesi ve kurumsal hizmetleri.",
            long_description=f"{name}, sektöründe kaliteli çözümler sunan lider bir kuruluştur.",
            email=f"info@{clean}",
            categories=json.dumps(cats, ensure_ascii=False),
            updated_at=_now_str(),
        )
        session.add(row)
        await session.commit()

    try:
        cats = json.loads(row.categories or "[]")
    except Exception:
        cats = [c.strip() for c in (row.categories or "").split(",") if c.strip()]

    return BacklinkProfileOut(
        domain=row.domain,
        name=row.name or clean,
        url=row.url or f"https://{clean}",
        description=row.description or "",
        long_description=row.long_description or "",
        email=row.email or f"info@{clean}",
        categories=cats if isinstance(cats, list) else [],
        updated_at=row.updated_at,
    )


async def save_profile(
    session: AsyncSession, domain: str, body: BacklinkProfileUpdate
) -> BacklinkProfileOut:
    clean = normalize_domain(domain)
    row = await session.get(BacklinkProfile, clean)
    if row is None:
        row = BacklinkProfile(domain=clean)
        session.add(row)
    row.name = body.name.strip()
    row.url = body.url.strip() or f"https://{clean}"
    row.description = body.description.strip()
    row.long_description = body.long_description.strip()
    row.email = body.email.strip()
    row.categories = json.dumps(body.categories, ensure_ascii=False)
    row.updated_at = _now_str()
    await session.commit()
    return await get_or_create_profile(session, clean)


async def get_targets() -> dict[str, Any]:
    targets = await asyncio.to_thread(load_targets_catalog)
    return {"total": len(targets), "targets": targets}


async def submit_backlink(
    session: AsyncSession, domain: str, site_name: str, target_url: str
) -> BacklinkSubmissionOut:
    profile = await get_or_create_profile(session, domain)
    res = await asyncio.to_thread(
        execute_single_submission,
        domain=profile.domain,
        target_name=site_name.strip(),
        target_url=target_url.strip(),
        profile=profile.model_dump(),
    )
    row = BacklinkSubmission(
        domain=profile.domain,
        site_name=res["site_name"],
        target_url=res["target_url"],
        status=res["status"],
        status_text=res["status_text"],
        screenshot_path=res["screenshot_path"],
        response_notes=res["response_notes"],
        submitted_at=_now_str(),
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return BacklinkSubmissionOut(
        id=row.id,
        domain=row.domain,
        site_name=row.site_name,
        target_url=row.target_url,
        status=row.status,
        status_text=row.status_text,
        screenshot_path=row.screenshot_path,
        response_notes=row.response_notes,
        submitted_at=row.submitted_at,
    )


async def list_history(session: AsyncSession, domain: str, limit: int = 50) -> list[BacklinkSubmissionOut]:
    clean = normalize_domain(domain)
    rows = (
        await session.execute(
            select(BacklinkSubmission)
            .where(BacklinkSubmission.domain == clean)
            .order_by(BacklinkSubmission.id.desc())
            .limit(limit)
        )
    ).scalars().all()
    return [
        BacklinkSubmissionOut(
            id=r.id,
            domain=r.domain,
            site_name=r.site_name,
            target_url=r.target_url,
            status=r.status,
            status_text=r.status_text,
            screenshot_path=r.screenshot_path,
            response_notes=r.response_notes,
            submitted_at=r.submitted_at,
        )
        for r in rows
    ]


async def delete_submission(session: AsyncSession, domain: str, submission_id: int) -> bool:
    clean = normalize_domain(domain)
    res = await session.execute(
        delete(BacklinkSubmission).where(
            BacklinkSubmission.domain == clean, BacklinkSubmission.id == submission_id
        )
    )
    await session.commit()
    return int(getattr(res, "rowcount", 0) or 0) > 0
