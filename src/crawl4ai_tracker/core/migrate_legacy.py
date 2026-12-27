"""One-time idempotent migration from legacy reports/<domain>/* JSON/TXT files into SQLite."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .domain import normalize_domain
from .models import Keyword, Project, Schedule


async def migrate_legacy_reports(session: AsyncSession, reports_dir: Path) -> dict[str, int]:
    """Import projects, keywords, excluded keywords, and schedule.json from legacy reports/."""
    stats = {"projects": 0, "keywords": 0, "schedules": 0}
    if not reports_dir.exists() or not reports_dir.is_dir():
        return stats

    now_str = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")

    for entry in sorted(reports_dir.iterdir()):
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        domain = normalize_domain(entry.name)
        if not domain:
            continue

        proj = (await session.execute(select(Project).where(Project.domain == domain))).scalar_one_or_none()
        if proj is None:
            session.add(Project(domain=domain, created_at=now_str))
            stats["projects"] += 1

        existing_kws = {
            row[0].lower()
            for row in (
                await session.execute(select(Keyword.keyword).where(Keyword.domain == domain))
            ).all()
        }

        for filename, is_excluded in (("keywords.txt", False), ("excluded_keywords.txt", True)):
            txt_path = entry / filename
            if txt_path.is_file():
                for line in txt_path.read_text(encoding="utf-8", errors="ignore").splitlines():
                    kw = line.strip()
                    if kw and kw.lower() not in existing_kws:
                        session.add(
                            Keyword(
                                domain=domain,
                                keyword=kw,
                                is_excluded=is_excluded,
                                created_at=now_str,
                            )
                        )
                        existing_kws.add(kw.lower())
                        stats["keywords"] += 1

        sched_path = entry / "schedule.json"
        if sched_path.is_file():
            existing_sched = await session.get(Schedule, domain)
            if existing_sched is None:
                try:
                    raw: dict[str, Any] = json.loads(sched_path.read_text(encoding="utf-8"))
                    weekdays = raw.get("weekdays")
                    if not isinstance(weekdays, list) or not weekdays:
                        weekdays = [0, 1, 2, 3, 4, 5, 6]
                    session.add(
                        Schedule(
                            domain=domain,
                            enabled=bool(raw.get("enabled", False)),
                            engine=str(raw.get("engine") or "google"),
                            device=str(raw.get("device") or "desktop"),
                            location=str(raw.get("location") or "tr"),
                            language=str(raw.get("language") or "tr"),
                            search_type=str(raw.get("search_type") or "web"),
                            interval_hours=int(raw.get("interval_hours") or 24),
                            schedule_mode=str(raw.get("schedule_mode") or "interval"),
                            run_time=str(raw.get("run_time") or "03:00"),
                            timezone=str(raw.get("timezone") or "Europe/Istanbul"),
                            weekdays_json=json.dumps(weekdays),
                            window_enabled=bool(raw.get("window_enabled", False)),
                            window_start=str(raw.get("window_start") or "02:00"),
                            window_end=str(raw.get("window_end") or "06:00"),
                            last_run=raw.get("last_run"),
                            next_run=raw.get("next_run"),
                            started_at=raw.get("started_at"),
                            last_outcome=raw.get("last_outcome"),
                            last_error=raw.get("last_error"),
                            updated_at=now_str,
                        )
                    )
                    stats["schedules"] += 1
                except Exception:
                    pass

    await session.commit()
    return stats
