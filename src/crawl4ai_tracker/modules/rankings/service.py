"""Rankings query, matrix aggregation, history, and export service."""

from __future__ import annotations

import csv
import io
import json
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ...adapters.engines.base import KeywordRankResult
from ...core.domain import normalize_domain
from ...core.exceptions import NotFoundError
from ...core.models import Keyword, Project, Ranking, ScanRun
from .matrix_ads import load_domain_ads_metrics
from .schemas import (
    CompetitorItem,
    KeywordDetailResponse,
    KeywordHistoryPoint,
    MatrixCell,
    MatrixResponse,
    MatrixRow,
    RankingItem,
    RankingsResponse,
    ScanRunDetail,
    ScanRunSummary,
    SerpFeaturesOut,
)


def _parse_serp_features(raw: str | None) -> SerpFeaturesOut:
    if not raw:
        return SerpFeaturesOut()
    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            return SerpFeaturesOut(**{k: v for k, v in data.items() if k in SerpFeaturesOut.model_fields})
    except Exception:
        pass
    return SerpFeaturesOut()


def _parse_competitors(row: Ranking) -> list[CompetitorItem]:
    if row.top_competitors_json:
        try:
            raw = json.loads(row.top_competitors_json)
            if isinstance(raw, list):
                return [CompetitorItem(**c) for c in raw if isinstance(c, dict) and c.get("domain")]
        except Exception:
            pass
    if row.top_competitor_domain and row.top_competitor_domain != "—":
        return [
            CompetitorItem(
                rank=1,
                domain=row.top_competitor_domain,
                url=row.top_competitor_url or f"https://{row.top_competitor_domain}",
            )
        ]
    return []


def _compute_delta(rank: int | None, prev_rank: int | None) -> int | None:
    if rank is not None and prev_rank is not None:
        return prev_rank - rank
    return None


def _row_to_item(
    row: Ranking,
    *,
    sparkline: list[int | None] | None = None,
    is_excluded: bool = False,
) -> RankingItem:
    return RankingItem(
        keyword=row.keyword,
        engine=row.engine,
        device=row.device,
        search_type=row.search_type,
        found=bool(row.found),
        rank=row.rank,
        prev_rank=row.prev_rank,
        delta=_compute_delta(row.rank, row.prev_rank),
        max_rank=row.max_rank,
        change=row.change or "—",
        url=row.url,
        title=row.title,
        top_competitor_domain=row.top_competitor_domain,
        top_competitor_url=row.top_competitor_url,
        top_competitors=_parse_competitors(row),
        serp_features=_parse_serp_features(row.serp_features),
        sparkline=sparkline or [],
        scanned_at=row.scanned_at,
        is_excluded=is_excluded,
    )


async def create_scan_run(
    session: AsyncSession,
    *,
    domain: str,
    engine: str,
    device: str,
    search_type: str,
    location: str,
    language: str,
    max_rank: int,
) -> int:
    """Create a ScanRun row (and Project if missing) and return its ID."""
    clean = normalize_domain(domain)
    now_str = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")

    if (
        await session.execute(select(Project).where(Project.domain == clean))
    ).scalar_one_or_none() is None:
        session.add(Project(domain=clean, created_at=now_str))

    run = ScanRun(
        domain=clean,
        engine=engine.lower(),
        device=device.lower(),
        search_type=search_type.lower(),
        location=location.lower(),
        language=language.lower(),
        max_rank=max_rank,
        scanned_at=now_str,
    )
    session.add(run)
    await session.commit()
    await session.refresh(run)
    return run.id


async def _add_ranking_row(
    session: AsyncSession,
    *,
    run_id: int,
    clean_domain: str,
    engine: str,
    device: str,
    search_type: str,
    max_rank: int,
    res: KeywordRankResult,
    now_str: str,
) -> None:
    prev_row = (
        await session.execute(
            select(Ranking.rank)
            .where(
                Ranking.domain == clean_domain,
                Ranking.keyword == res.keyword,
                Ranking.engine == engine.lower(),
                Ranking.device == device.lower(),
                Ranking.search_type == search_type.lower(),
            )
            .order_by(Ranking.id.desc())
            .limit(1)
        )
    ).first()
    prev_rank = prev_row[0] if prev_row else None

    if prev_rank is None and res.rank is not None:
        change = "YENİ"
    elif prev_rank is not None and res.rank is None:
        change = f"KAYIP (önce: {prev_rank})"
    elif prev_rank is not None and res.rank is not None:
        diff = prev_rank - res.rank
        change = f"+{diff}" if diff > 0 else (f"{diff}" if diff < 0 else "0")
    else:
        change = "—"

    top_comp_dom = res.top_competitors[0].domain if res.top_competitors else "—"
    top_comp_url = res.top_competitors[0].url if res.top_competitors else "—"
    comps_json = json.dumps(
        [
            {"rank": c.rank, "domain": c.domain, "url": c.url, "title": c.title}
            for c in res.top_competitors[:10]
        ],
        ensure_ascii=False,
    )
    sf_json = json.dumps(res.serp_features.to_dict(), ensure_ascii=False)

    session.add(
        Ranking(
            run_id=run_id,
            domain=clean_domain,
            keyword=res.keyword,
            engine=engine.lower(),
            device=device.lower(),
            search_type=search_type.lower(),
            found=bool(res.found),
            rank=res.rank,
            prev_rank=prev_rank,
            max_rank=max_rank,
            change=change,
            url=res.url,
            title=res.title,
            top_competitor_domain=top_comp_dom,
            top_competitor_url=top_comp_url,
            serp_features=sf_json,
            top_competitors_json=comps_json,
            scanned_at=now_str,
        )
    )


async def record_single_ranking(
    session: AsyncSession,
    *,
    run_id: int,
    domain: str,
    engine: str,
    device: str,
    search_type: str,
    max_rank: int,
    result: KeywordRankResult,
) -> None:
    """Persist one scanned keyword result immediately so live views update in real time."""
    clean = normalize_domain(domain)
    now_str = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
    await _add_ranking_row(
        session,
        run_id=run_id,
        clean_domain=clean,
        engine=engine,
        device=device,
        search_type=search_type,
        max_rank=max_rank,
        res=result,
        now_str=now_str,
    )
    await session.commit()


async def record_scan_results(
    session: AsyncSession,
    *,
    domain: str,
    engine: str,
    device: str,
    search_type: str,
    location: str,
    language: str,
    max_rank: int,
    results: list[KeywordRankResult],
) -> int:
    """Persist a completed engine/device scan run atomically in SQLite."""
    clean = normalize_domain(domain)
    now_str = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")

    if (
        await session.execute(select(Project).where(Project.domain == clean))
    ).scalar_one_or_none() is None:
        session.add(Project(domain=clean, created_at=now_str))

    run = ScanRun(
        domain=clean,
        engine=engine.lower(),
        device=device.lower(),
        search_type=search_type.lower(),
        location=location.lower(),
        language=language.lower(),
        max_rank=max_rank,
        scanned_at=now_str,
    )
    session.add(run)
    await session.flush()

    for res in results:
        await _add_ranking_row(
            session,
            run_id=run.id,
            clean_domain=clean,
            engine=engine,
            device=device,
            search_type=search_type,
            max_rank=max_rank,
            res=res,
            now_str=now_str,
        )

    await session.commit()
    return run.id


async def get_latest_rankings(
    session: AsyncSession,
    *,
    domain: str,
    engine: str = "google",
    search_type: str = "web",
    device: str = "all",
) -> RankingsResponse:
    clean = normalize_domain(domain)
    eng = engine.lower().strip() or "google"
    st = search_type.lower().strip() or "web"
    dev = device.lower().strip() or "all"

    kw_rows = (
        await session.execute(select(Keyword.keyword, Keyword.is_excluded).where(Keyword.domain == clean))
    ).all()
    active_kws = [k for k, ex in kw_rows if not ex]
    excluded_set = {k.lower() for k, ex in kw_rows if ex}

    filters: list[Any] = [
        Ranking.domain == clean,
        Ranking.engine == eng,
        Ranking.search_type == st,
    ]
    if dev in ("desktop", "mobile"):
        filters.append(Ranking.device == dev)

    # Fetch recent rankings ordered newest first to extract latest + 7-point sparkline
    all_rows = (
        await session.execute(
            select(Ranking).where(*filters).order_by(Ranking.id.desc()).limit(5000)
        )
    ).scalars().all()

    latest_map: dict[tuple[str, str], Ranking] = {}
    spark_map: dict[tuple[str, str], list[int | None]] = defaultdict(list)

    for r in all_rows:
        key = (r.keyword.lower(), r.device)
        if key not in latest_map:
            latest_map[key] = r
        if len(spark_map[key]) < 7:
            spark_map[key].append(r.rank)

    items: list[RankingItem] = []
    seen_kw_lower: set[str] = set()
    last_updated: str | None = None

    for key, row in latest_map.items():
        if row.scanned_at and (last_updated is None or row.scanned_at > last_updated):
            last_updated = row.scanned_at
        seen_kw_lower.add(row.keyword.lower())
        items.append(
            _row_to_item(
                row,
                sparkline=list(reversed(spark_map[key])),
                is_excluded=row.keyword.lower() in excluded_set,
            )
        )

    # Include unscanned active keywords as placeholder rows
    for kw in active_kws:
        if kw.lower() not in seen_kw_lower:
            items.append(
                RankingItem(
                    keyword=kw,
                    engine=eng,
                    device="desktop" if dev == "all" else dev,
                    search_type=st,
                    found=False,
                    rank=None,
                    prev_rank=None,
                    delta=None,
                    change="Taranmadı",
                    is_excluded=False,
                )
            )

    items.sort(key=lambda it: (it.rank is None, it.rank or 9999, it.keyword.lower()))
    found_ranks = [it.rank for it in items if it.rank is not None and not it.is_excluded]
    active_items = [it for it in items if not it.is_excluded]

    return RankingsResponse(
        domain=clean,
        engine=eng,
        search_type=st,
        device=dev,
        last_updated=last_updated,
        total_keywords=len(active_items),
        ranked_count=len(found_ranks),
        top3_count=sum(1 for r in found_ranks if r <= 3),
        top10_count=sum(1 for r in found_ranks if r <= 10),
        avg_rank=round(sum(found_ranks) / len(found_ranks), 1) if found_ranks else None,
        items=items,
    )


async def get_keyword_detail(
    session: AsyncSession, domain: str, keyword: str
) -> KeywordDetailResponse:
    clean = normalize_domain(domain)
    rows = (
        await session.execute(
            select(Ranking)
            .where(Ranking.domain == clean, func.lower(Ranking.keyword) == keyword.strip().lower())
            .order_by(Ranking.id.desc())
            .limit(400)
        )
    ).scalars().all()

    latest_slots: dict[tuple[str, str, str], Ranking] = {}
    history: list[KeywordHistoryPoint] = []
    for r in rows:
        slot = (r.engine, r.device, r.search_type)
        if slot not in latest_slots:
            latest_slots[slot] = r
        if r.scanned_at:
            history.append(
                KeywordHistoryPoint(
                    scanned_at=r.scanned_at,
                    engine=r.engine,
                    device=r.device,
                    search_type=r.search_type,
                    rank=r.rank,
                    url=r.url,
                )
            )
    history.reverse()

    return KeywordDetailResponse(
        domain=clean,
        keyword=keyword,
        latest_by_slot=[_row_to_item(r) for r in latest_slots.values()],
        history=history,
    )


DEFAULT_ENGINE_ORDER: tuple[str, ...] = ("google", "bing", "yandex", "duckduckgo")


def _is_better_matrix_cell(candidate: MatrixCell, current: MatrixCell) -> bool:
    """Return True if `candidate` represents a better rank than `current`."""
    if candidate.rank is not None:
        if current.rank is None or candidate.rank < current.rank:
            return True
        if candidate.rank > current.rank:
            return False
    elif current.rank is not None:
        return False
    return (candidate.scanned_at or "") > (current.scanned_at or "")


async def get_cross_engine_matrix(
    session: AsyncSession, domain: str, search_type: str = "web"
) -> MatrixResponse:
    clean = normalize_domain(domain)
    st = search_type.lower().strip() or "web"

    active_kws = [
        r[0]
        for r in (
            await session.execute(
                select(Keyword.keyword)
                .where(Keyword.domain == clean, Keyword.is_excluded.is_(False))
                .order_by(Keyword.id.asc())
            )
        ).all()
    ]

    latest_subq = (
        select(
            Ranking.keyword,
            Ranking.engine,
            Ranking.device,
            func.max(Ranking.id).label("max_id"),
        )
        .where(Ranking.domain == clean, Ranking.search_type == st)
        .group_by(Ranking.keyword, Ranking.engine, Ranking.device)
        .subquery()
    )
    rows = (
        await session.execute(
            select(Ranking).join(latest_subq, Ranking.id == latest_subq.c.max_id)
        )
    ).scalars().all()

    engines_set: set[str] = set()
    kw_cells: dict[str, dict[str, MatrixCell]] = defaultdict(dict)
    kw_labels: dict[str, str] = {k.lower(): k for k in active_kws}

    for r in rows:
        eng = (r.engine or "").strip().lower()
        if not eng:
            continue
        engines_set.add(eng)
        low = r.keyword.lower()
        kw_labels.setdefault(low, r.keyword)
        candidate = MatrixCell(
            rank=r.rank,
            prev_rank=r.prev_rank,
            delta=_compute_delta(r.rank, r.prev_rank),
            url=r.url,
            scanned_at=r.scanned_at,
        )
        existing = kw_cells[low].get(eng)
        if existing is None or _is_better_matrix_cell(candidate, existing):
            kw_cells[low][eng] = candidate

    ordered_slots: list[str]
    if engines_set:
        ordered_slots = [e for e in DEFAULT_ENGINE_ORDER if e in engines_set] + sorted(
            e for e in engines_set if e not in DEFAULT_ENGINE_ORDER
        )
    else:
        ordered_slots = list(DEFAULT_ENGINE_ORDER)

    ads_map, ads_last_updated = await load_domain_ads_metrics(session, clean)
    matrix_rows = [
        MatrixRow(
            keyword=label,
            cells=kw_cells.get(low, {}),
            ads_metrics=ads_map.get(low),
        )
        for low, label in kw_labels.items()
    ]
    return MatrixResponse(
        domain=clean,
        search_type=st,
        slots=ordered_slots,
        rows=matrix_rows,
        ads_last_updated=ads_last_updated,
    )


async def list_scan_runs(session: AsyncSession, domain: str, limit: int = 50) -> list[ScanRunSummary]:
    clean = normalize_domain(domain)
    runs = (
        await session.execute(
            select(ScanRun)
            .where(ScanRun.domain == clean)
            .order_by(ScanRun.id.desc())
            .limit(limit)
        )
    ).scalars().all()
    if not runs:
        return []

    run_ids = [r.id for r in runs]
    counts_rows = (
        await session.execute(
            select(
                Ranking.run_id,
                func.count(Ranking.id),
                func.sum(Ranking.found),
            )
            .where(Ranking.run_id.in_(run_ids))
            .group_by(Ranking.run_id)
        )
    ).all()
    counts = {rid: (int(tot or 0), int(found or 0)) for rid, tot, found in counts_rows}

    return [
        ScanRunSummary(
            id=r.id,
            domain=r.domain,
            engine=r.engine,
            device=r.device,
            search_type=r.search_type,
            location=r.location,
            language=r.language,
            max_rank=r.max_rank,
            scanned_at=r.scanned_at,
            keyword_count=counts.get(r.id, (0, 0))[0],
            found_count=counts.get(r.id, (0, 0))[1],
        )
        for r in runs
    ]


async def get_scan_run_detail(
    session: AsyncSession, domain: str, run_id: int
) -> ScanRunDetail:
    clean = normalize_domain(domain)
    run = (
        await session.execute(
            select(ScanRun).where(ScanRun.id == run_id, ScanRun.domain == clean)
        )
    ).scalar_one_or_none()
    if run is None:
        raise NotFoundError(f"Tarama kaydı bulunamadı (id={run_id}).")

    rows = (
        await session.execute(
            select(Ranking).where(Ranking.run_id == run_id).order_by(Ranking.id.asc())
        )
    ).scalars().all()
    summary = ScanRunSummary(
        id=run.id,
        domain=run.domain,
        engine=run.engine,
        device=run.device,
        search_type=run.search_type,
        location=run.location,
        language=run.language,
        max_rank=run.max_rank,
        scanned_at=run.scanned_at,
        keyword_count=len(rows),
        found_count=sum(1 for r in rows if r.found),
    )
    return ScanRunDetail(run=summary, items=[_row_to_item(r) for r in rows])


async def delete_scan_run(session: AsyncSession, domain: str, run_id: int) -> bool:
    clean = normalize_domain(domain)
    await session.execute(delete(Ranking).where(Ranking.run_id == run_id, Ranking.domain == clean))
    res = await session.execute(delete(ScanRun).where(ScanRun.id == run_id, ScanRun.domain == clean))
    await session.commit()
    return int(getattr(res, "rowcount", 0) or 0) > 0


async def export_rankings_csv(
    session: AsyncSession, domain: str, engine: str = "google", search_type: str = "web"
) -> str:
    data = await get_latest_rankings(session, domain=domain, engine=engine, search_type=search_type)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        ["Anahtar Kelime", "Motor", "Cihaz", "Kanal", "Sıra", "Önceki", "Değişim", "URL", "1. Rakip", "Tarih"]
    )
    for it in data.items:
        writer.writerow([
            it.keyword,
            it.engine,
            it.device,
            it.search_type,
            it.rank if it.rank is not None else "—",
            it.prev_rank if it.prev_rank is not None else "—",
            it.delta if it.delta is not None else it.change,
            it.url or "—",
            it.top_competitor_domain or "—",
            it.scanned_at or "—",
        ])
    return "\ufeff" + buf.getvalue()


async def export_rankings_md(
    session: AsyncSession, domain: str, engine: str = "google", search_type: str = "web"
) -> str:
    data = await get_latest_rankings(session, domain=domain, engine=engine, search_type=search_type)
    lines = [
        f"# {data.domain} — SEO Sıralama Raporu ({data.engine.upper()} / {data.search_type.upper()})",
        f"Son güncelleme: {data.last_updated or '—'} | Top 3: {data.top3_count} | Top 10: {data.top10_count} | Ort. Sıra: {data.avg_rank or '—'}",
        "",
        "| Anahtar Kelime | Cihaz | Sıra | Değişim | URL | 1. Rakip |",
        "|---|---|---:|---:|---|---|",
    ]
    for it in data.items:
        rank_s = f"#{it.rank}" if it.rank is not None else "—"
        delta_s = f"+{it.delta}" if it.delta and it.delta > 0 else (str(it.delta) if it.delta is not None else it.change)
        lines.append(
            f"| {it.keyword} | {it.device} | {rank_s} | {delta_s} | {it.url or '—'} | {it.top_competitor_domain or '—'} |"
        )
    return "\n".join(lines) + "\n"
