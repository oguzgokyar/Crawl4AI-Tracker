"""SQLite-backed scheduler service with atomic claim/release (zero file locks)."""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.domain import normalize_domain
from ...core.exceptions import ValidationError
from ...core.models import Schedule
from .arithmetic import UTC, next_due, normalize_settings, parse_timestamp
from .schemas import ScheduleOut, ScheduleUpdate


def _row_to_out(row: Schedule) -> ScheduleOut:
    try:
        weekdays = json.loads(row.weekdays_json or "[0,1,2,3,4,5,6]")
    except Exception:
        weekdays = [0, 1, 2, 3, 4, 5, 6]
    return ScheduleOut(
        domain=row.domain,
        enabled=bool(row.enabled),
        engine=row.engine,
        device=row.device,
        location=row.location,
        language=row.language,
        search_type=row.search_type,
        interval_hours=row.interval_hours,
        schedule_mode=row.schedule_mode,
        run_time=row.run_time,
        timezone=row.timezone,
        weekdays=weekdays,
        window_enabled=bool(row.window_enabled),
        window_start=row.window_start,
        window_end=row.window_end,
        last_run=row.last_run,
        next_run=row.next_run,
        last_outcome=row.last_outcome,
        last_error=row.last_error,
        updated_at=row.updated_at,
    )


async def get_schedule(session: AsyncSession, domain: str) -> ScheduleOut:
    clean = normalize_domain(domain)
    row = await session.get(Schedule, clean)
    if row is None:
        return ScheduleOut(domain=clean)
    return _row_to_out(row)


async def list_schedules(session: AsyncSession) -> list[ScheduleOut]:
    rows = (await session.execute(select(Schedule).order_by(Schedule.domain.asc()))).scalars().all()
    return [_row_to_out(r) for r in rows]


async def save_schedule(
    session: AsyncSession, domain: str, body: ScheduleUpdate
) -> ScheduleOut:
    clean = normalize_domain(domain)
    try:
        norm = normalize_settings(body.model_dump())
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc

    now = datetime.now(UTC)
    row = await session.get(Schedule, clean)
    if row is None:
        row = Schedule(domain=clean)
        session.add(row)

    row.enabled = norm["enabled"]
    row.engine = body.engine.strip().lower() or "google"
    row.device = body.device.strip().lower() or "desktop"
    row.location = body.location.strip().lower() or "tr"
    row.language = body.language.strip().lower() or "tr"
    row.search_type = body.search_type.strip().lower() or "web"
    row.interval_hours = int(norm["interval_hours"])
    row.schedule_mode = norm["schedule_mode"]
    row.run_time = norm["run_time"]
    row.timezone = norm["timezone"]
    row.weekdays_json = json.dumps(norm["weekdays"])
    row.window_enabled = norm["window_enabled"]
    row.window_start = norm["window_start"]
    row.window_end = norm["window_end"]
    row.updated_at = now.isoformat()
    row.claim_token = None
    row.claimed_at = None
    row.next_run = next_due({**norm, "last_run": row.last_run, "started_at": row.started_at}, now).isoformat() if row.enabled else None

    await session.commit()
    await session.refresh(row)
    return _row_to_out(row)


async def claim_due_schedule(session: AsyncSession, now: datetime | None = None) -> tuple[ScheduleOut, str] | None:
    """Atomically claim one due schedule using SQLite UPDATE ... WHERE claim_token IS NULL."""
    now = (now or datetime.now(UTC)).astimezone(UTC)
    rows = (
        await session.execute(
            select(Schedule).where(Schedule.enabled.is_(True), Schedule.claim_token.is_(None))
        )
    ).scalars().all()

    for row in rows:
        due = parse_timestamp(row.next_run)
        if due is None or due > now:
            continue
        token = uuid.uuid4().hex
        res = await session.execute(
            update(Schedule)
            .where(Schedule.domain == row.domain, Schedule.claim_token.is_(None))
            .values(claim_token=token, claimed_at=now.isoformat(), started_at=now.isoformat())
        )
        await session.commit()
        if int(getattr(res, "rowcount", 0) or 0) == 1:
            await session.refresh(row)
            return _row_to_out(row), token
    return None


async def finish_schedule(
    session: AsyncSession,
    domain: str,
    token: str,
    outcome: str,
    error: str | None = None,
    now: datetime | None = None,
) -> None:
    now = (now or datetime.now(UTC)).astimezone(UTC)
    row = await session.get(Schedule, normalize_domain(domain))
    if row is None or row.claim_token != token:
        return
    row.claim_token = None
    row.claimed_at = None
    row.last_run = now.isoformat()
    row.last_outcome = outcome
    row.last_error = error
    row.updated_at = now.isoformat()
    if row.enabled:
        sched_dict: dict[str, Any] = _row_to_out(row).model_dump()
        sched_dict["started_at"] = row.started_at
        row.next_run = next_due(sched_dict, now).isoformat()
    await session.commit()
