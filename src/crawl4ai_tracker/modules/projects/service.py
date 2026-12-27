"""Business logic for project CRUD and Overview KPI aggregations."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.domain import normalize_domain
from ...core.exceptions import NotFoundError, ValidationError
from ...core.models import (
    BacklinkProfile,
    BacklinkSubmission,
    DomainIntegration,
    GoogleApiKey,
    IndexNowKey,
    IndexNowSubmission,
    Keyword,
    KeywordDiscovery,
    Project,
    Ranking,
    ScanRun,
    Schedule,
)
from .schemas import (
    EngineBreakdownItem,
    ProjectOverviewResponse,
    ProjectSummary,
    RankMoverItem,
    TrendPoint,
)


def _visibility_from_ranks(ranks: list[int | None], total: int) -> float:
    if total <= 0:
        return 0.0
    score = 0.0
    for r in ranks:
        if r is not None and 1 <= r <= 30:
            score += (31 - r) / 30.0
    return round((score / total) * 100.0, 1)


async def list_projects(session: AsyncSession) -> list[ProjectSummary]:
    projects = (await session.execute(select(Project).order_by(Project.domain.asc()))).scalars().all()
    if not projects:
        return []

    kw_rows = (
        await session.execute(
            select(Keyword.domain, Keyword.is_excluded, func.count(Keyword.id)).group_by(
                Keyword.domain, Keyword.is_excluded
            )
        )
    ).all()
    kw_counts: dict[str, tuple[int, int]] = {}
    for dom, is_ex, cnt in kw_rows:
        active, excl = kw_counts.get(dom, (0, 0))
        if is_ex:
            excl = int(cnt)
        else:
            active = int(cnt)
        kw_counts[dom] = (active, excl)

    last_runs = dict(
        (
            await session.execute(
                select(ScanRun.domain, func.max(ScanRun.scanned_at)).group_by(ScanRun.domain)
            )
        ).all()
    )

    latest_subq = (
        select(
            Ranking.domain,
            Ranking.keyword,
            Ranking.engine,
            Ranking.device,
            Ranking.search_type,
            func.max(Ranking.id).label("max_id"),
        )
        .where(Ranking.search_type == "web")
        .group_by(Ranking.domain, Ranking.keyword, Ranking.engine, Ranking.device, Ranking.search_type)
        .subquery()
    )
    latest_rows = (
        await session.execute(
            select(Ranking.domain, Ranking.keyword, Ranking.rank).join(
                latest_subq, Ranking.id == latest_subq.c.max_id
            )
        )
    ).all()

    best_by_domain_kw: dict[str, dict[str, int | None]] = defaultdict(dict)
    for dom, kw, rank in latest_rows:
        cur = best_by_domain_kw[dom].get(kw)
        if rank is not None and (cur is None or rank < cur):
            best_by_domain_kw[dom][kw] = rank
        elif kw not in best_by_domain_kw[dom]:
            best_by_domain_kw[dom][kw] = None

    summaries: list[ProjectSummary] = []
    for p in projects:
        active_cnt, excl_cnt = kw_counts.get(p.domain, (0, 0))
        kw_ranks = list(best_by_domain_kw.get(p.domain, {}).values())
        found_ranks = [r for r in kw_ranks if r is not None]
        denom = max(active_cnt, len(kw_ranks))
        summaries.append(
            ProjectSummary(
                domain=p.domain,
                keywords_count=active_cnt,
                excluded_count=excl_cnt,
                ranked_count=len(found_ranks),
                top3_count=sum(1 for r in found_ranks if r <= 3),
                top10_count=sum(1 for r in found_ranks if r <= 10),
                avg_rank=round(sum(found_ranks) / len(found_ranks), 1) if found_ranks else None,
                visibility_score=_visibility_from_ranks(kw_ranks, denom),
                last_scanned_at=last_runs.get(p.domain),
                created_at=p.created_at,
            )
        )
    return summaries


async def create_project(
    session: AsyncSession, domain: str, initial_keywords: list[str]
) -> ProjectSummary:
    clean = normalize_domain(domain)
    if not clean or "." not in clean:
        raise ValidationError("Geçerli bir alan adı giriniz (örn: example.com).")

    now_str = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
    existing = (await session.execute(select(Project).where(Project.domain == clean))).scalar_one_or_none()
    if existing is None:
        session.add(Project(domain=clean, created_at=now_str))

    existing_kws = {
        r[0].lower()
        for r in (await session.execute(select(Keyword.keyword).where(Keyword.domain == clean))).all()
    }
    for kw in initial_keywords:
        cleaned_kw = kw.strip()
        if cleaned_kw and cleaned_kw.lower() not in existing_kws:
            session.add(Keyword(domain=clean, keyword=cleaned_kw, is_excluded=False, created_at=now_str))
            existing_kws.add(cleaned_kw.lower())

    if await session.get(Schedule, clean) is None:
        session.add(Schedule(domain=clean, enabled=False, updated_at=now_str))

    await session.commit()
    all_projects = await list_projects(session)
    match = next((p for p in all_projects if p.domain == clean), None)
    if match is None:
        raise NotFoundError(f"Proje bulunamadı: {clean}")
    return match


async def delete_project(session: AsyncSession, domain: str) -> bool:
    clean = normalize_domain(domain)
    proj = (await session.execute(select(Project).where(Project.domain == clean))).scalar_one_or_none()
    if proj is None:
        raise NotFoundError(f"Proje bulunamadı: {clean}")

    for model in (
        Ranking,
        ScanRun,
        Keyword,
        Schedule,
        IndexNowKey,
        IndexNowSubmission,
        BacklinkProfile,
        BacklinkSubmission,
        DomainIntegration,
        KeywordDiscovery,
        Project,
    ):
        await session.execute(delete(model).where(model.domain == clean))
    await session.commit()
    return True


async def get_project_overview(session: AsyncSession, domain: str) -> ProjectOverviewResponse:
    clean = normalize_domain(domain)
    summaries = await list_projects(session)
    project = next((p for p in summaries if p.domain == clean), None)
    if project is None:
        raise NotFoundError(f"Proje bulunamadı: {clean}")

    # Latest per (keyword, engine, device) for web
    latest_subq = (
        select(
            Ranking.keyword,
            Ranking.engine,
            Ranking.device,
            func.max(Ranking.id).label("max_id"),
        )
        .where(Ranking.domain == clean, Ranking.search_type == "web")
        .group_by(Ranking.keyword, Ranking.engine, Ranking.device)
        .subquery()
    )
    latest_rows = (
        await session.execute(
            select(Ranking).join(latest_subq, Ranking.id == latest_subq.c.max_id)
        )
    ).scalars().all()

    # Movers (gainers & losers)
    movers: list[RankMoverItem] = []
    by_engine: dict[str, list[Ranking]] = defaultdict(list)
    for row in latest_rows:
        by_engine[row.engine].append(row)
        if row.rank is not None and row.prev_rank is not None:
            delta = row.prev_rank - row.rank
            if delta != 0:
                movers.append(
                    RankMoverItem(
                        keyword=row.keyword,
                        engine=row.engine,
                        device=row.device,
                        rank=row.rank,
                        prev_rank=row.prev_rank,
                        delta=delta,
                        url=row.url,
                    )
                )

    gainers = sorted([m for m in movers if m.delta > 0], key=lambda m: m.delta, reverse=True)[:5]
    losers = sorted([m for m in movers if m.delta < 0], key=lambda m: m.delta)[:5]

    engines_breakdown: list[EngineBreakdownItem] = []
    for eng, rows in sorted(by_engine.items()):
        best_kw: dict[str, int | None] = {}
        for r in rows:
            cur = best_kw.get(r.keyword)
            if r.rank is not None and (cur is None or r.rank < cur):
                best_kw[r.keyword] = r.rank
            elif r.keyword not in best_kw:
                best_kw[r.keyword] = None
        found = [v for v in best_kw.values() if v is not None]
        engines_breakdown.append(
            EngineBreakdownItem(
                engine=eng,
                total_keywords=len(best_kw),
                ranked_count=len(found),
                top3_count=sum(1 for v in found if v <= 3),
                top10_count=sum(1 for v in found if v <= 10),
                avg_rank=round(sum(found) / len(found), 1) if found else None,
            )
        )

    # Trend points grouped by date (last 30 distinct scan dates)
    all_web_rows = (
        await session.execute(
            select(Ranking.scanned_at, Ranking.keyword, Ranking.rank)
            .where(Ranking.domain == clean, Ranking.search_type == "web", Ranking.scanned_at.is_not(None))
            .order_by(Ranking.scanned_at.asc())
        )
    ).all()
    by_day: dict[str, dict[str, int | None]] = defaultdict(dict)
    for scanned_at, kw, rank in all_web_rows:
        day = str(scanned_at)[:10]
        cur = by_day[day].get(kw)
        if rank is not None and (cur is None or rank < cur):
            by_day[day][kw] = rank
        elif kw not in by_day[day]:
            by_day[day][kw] = None

    trend: list[TrendPoint] = []
    for day in sorted(by_day.keys())[-30:]:
        vals = list(by_day[day].values())
        found = [v for v in vals if v is not None]
        trend.append(
            TrendPoint(
                date=day,
                avg_rank=round(sum(found) / len(found), 1) if found else None,
                visibility=_visibility_from_ranks(vals, max(project.keywords_count, len(vals))),
                ranked_count=len(found),
                top10_count=sum(1 for v in found if v <= 10),
            )
        )

    sched = await session.get(Schedule, clean)
    keys = (await session.execute(select(GoogleApiKey).where(GoogleApiKey.is_active.is_(True)))).scalars().all()
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    total_cap = sum(k.daily_limit for k in keys)
    total_used = sum(k.usage_today if k.last_used_date == today else 0 for k in keys)

    return ProjectOverviewResponse(
        project=project,
        trend=trend,
        gainers=gainers,
        losers=losers,
        engines=engines_breakdown,
        schedule_enabled=bool(sched.enabled) if sched else False,
        next_scheduled_run=sched.next_run if sched and sched.enabled else None,
        api_pool_remaining=max(0, total_cap - total_used),
        api_pool_capacity=total_cap,
    )
