"""Period- and engine-filtered rank movers (gainers & losers) aggregation."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.domain import normalize_domain
from ...core.exceptions import NotFoundError, ValidationError
from ...core.models import Keyword, Project, Ranking
from .schemas import ProjectMoversResponse, RankMoverItem

MoverPeriod = Literal["daily", "weekly", "monthly"]

_PERIOD_DAYS: dict[MoverPeriod, int] = {
    "daily": 1,
    "weekly": 7,
    "monthly": 30,
}


def _parse_scanned_at(raw: str | None) -> datetime | None:
    if not raw:
        return None
    text = raw.strip()
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        try:
            dt = datetime.strptime(text[:19], "%Y-%m-%d %H:%M:%S")
        except ValueError:
            return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _select_baseline(
    history: list[tuple[datetime, Ranking]],
    curr_dt: datetime,
    period: MoverPeriod,
) -> tuple[datetime, Ranking] | None:
    """Select the baseline scan for a slot given daily/weekly/monthly comparison window."""
    if not history:
        return None

    if period == "daily":
        # Ideal: latest scan 12h..48h before curr (handles daily cron jitter cleanly)
        min_ideal = curr_dt - timedelta(hours=48)
        max_ideal = curr_dt - timedelta(hours=12)
        ideal = [pair for pair in history if min_ideal <= pair[0] <= max_ideal]
        if ideal:
            return ideal[-1]
        # Fallback: earliest earlier scan within the last 24h (e.g. multiple scans same day)
        same_day = [pair for pair in history if curr_dt - timedelta(hours=24) <= pair[0] < curr_dt]
        return same_day[0] if same_day else None

    if period == "weekly":
        # Ideal: latest scan 6d..10d before curr
        ideal = [
            pair
            for pair in history
            if curr_dt - timedelta(days=10) <= pair[0] <= curr_dt - timedelta(days=6)
        ]
        if ideal:
            return ideal[-1]
        # Fallback: earliest scan inside the 7-day window strictly before curr
        in_window = [pair for pair in history if curr_dt - timedelta(days=7) <= pair[0] < curr_dt]
        return in_window[0] if in_window else None

    # monthly (30d)
    ideal = [
        pair
        for pair in history
        if curr_dt - timedelta(days=35) <= pair[0] <= curr_dt - timedelta(days=25)
    ]
    if ideal:
        return ideal[-1]
    in_window = [pair for pair in history if curr_dt - timedelta(days=30) <= pair[0] < curr_dt]
    return in_window[0] if in_window else None


async def get_project_movers(
    session: AsyncSession,
    domain: str,
    *,
    period: str = "daily",
    engine: str = "all",
) -> ProjectMoversResponse:
    """Return full list of gainers (+1 or more) and losers (-1 or less) for period & engine."""
    clean = normalize_domain(domain)
    proj = (
        await session.execute(select(Project).where(Project.domain == clean))
    ).scalar_one_or_none()
    if proj is None:
        raise NotFoundError(f"Proje bulunamadı: {clean}")

    period_key = (period or "daily").strip().lower()
    if period_key not in _PERIOD_DAYS:
        raise ValidationError("Geçersiz dönem. Geçerli değerler: daily, weekly, monthly.")
    typed_period: MoverPeriod = period_key  # type: ignore[assignment]
    window_days = _PERIOD_DAYS[typed_period]

    engine_key = (engine or "all").strip().lower() or "all"

    excluded_low = {
        str(r[0]).strip().lower()
        for r in (
            await session.execute(
                select(Keyword.keyword).where(
                    Keyword.domain == clean, Keyword.is_excluded.is_(True)
                )
            )
        ).all()
    }

    stmt = (
        select(Ranking)
        .where(
            Ranking.domain == clean,
            Ranking.search_type == "web",
            Ranking.rank.is_not(None),
            Ranking.scanned_at.is_not(None),
        )
        .order_by(Ranking.scanned_at.asc(), Ranking.id.asc())
    )
    if engine_key != "all":
        stmt = stmt.where(Ranking.engine == engine_key)

    rows = (await session.execute(stmt)).scalars().all()
    if not rows:
        return ProjectMoversResponse(
            domain=clean,
            period=typed_period,
            engine=engine_key,
        )

    slots: dict[tuple[str, str, str], list[tuple[datetime, Ranking]]] = defaultdict(list)
    anchor_dt: datetime | None = None
    for row in rows:
        if row.keyword.strip().lower() in excluded_low:
            continue
        dt = _parse_scanned_at(row.scanned_at)
        if dt is None:
            continue
        if anchor_dt is None or dt > anchor_dt:
            anchor_dt = dt
        slots[(row.keyword, row.engine, row.device)].append((dt, row))

    if anchor_dt is None:
        return ProjectMoversResponse(
            domain=clean,
            period=typed_period,
            engine=engine_key,
        )

    # Anchor active cutoff on the project's latest scan date so inactive/old keywords
    # do not leak into shorter periods, while the latest scan day always stays populated.
    active_cutoff = anchor_dt - timedelta(days=window_days)

    gainers: list[RankMoverItem] = []
    losers: list[RankMoverItem] = []

    for series in slots.values():
        if len(series) < 2:
            continue
        curr_dt, curr_row = series[-1]
        if curr_dt < active_cutoff or curr_row.rank is None:
            continue

        baseline = _select_baseline(series[:-1], curr_dt, typed_period)
        if baseline is None:
            continue
        _prev_dt, prev_row = baseline
        if prev_row.rank is None:
            continue

        delta = prev_row.rank - curr_row.rank
        if delta == 0:
            continue

        item = RankMoverItem(
            keyword=curr_row.keyword,
            engine=curr_row.engine,
            device=curr_row.device,
            rank=curr_row.rank,
            prev_rank=prev_row.rank,
            delta=delta,
            url=curr_row.url,
            scanned_at=curr_row.scanned_at,
            prev_scanned_at=prev_row.scanned_at,
        )
        if delta > 0:
            gainers.append(item)
        else:
            losers.append(item)

    gainers.sort(key=lambda m: (-m.delta, m.rank if m.rank is not None else 999, m.keyword.lower()))
    losers.sort(key=lambda m: (m.delta, -(m.rank if m.rank is not None else 0), m.keyword.lower()))

    return ProjectMoversResponse(
        domain=clean,
        period=typed_period,
        engine=engine_key,
        anchor_date=anchor_dt.strftime("%Y-%m-%d %H:%M:%S"),
        total_gainers=len(gainers),
        total_losers=len(losers),
        gainers=gainers,
        losers=losers,
    )
