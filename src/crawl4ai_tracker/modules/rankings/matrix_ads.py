"""Google Ads historical metrics storage & live refresh for the Cross-Engine Matrix."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...adapters.connectors.google_ads import fetch_keyword_historical_metrics
from ...core.domain import normalize_domain
from ...core.exceptions import AppError, ValidationError
from ...core.models import Keyword, KeywordAdsMetric, Ranking
from ..vault import service as vault_service
from .schemas import MatrixAdsMetrics, MatrixRefreshAdsResponse


def _now_str() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")


async def load_domain_ads_metrics(
    session: AsyncSession,
    domain: str,
    location: str = "tr",
    language: str = "tr",
) -> tuple[dict[str, MatrixAdsMetrics], str | None]:
    clean = normalize_domain(domain)
    loc = location.lower().strip() or "tr"
    lang = language.lower().strip() or "tr"

    rows = (
        await session.execute(
            select(KeywordAdsMetric).where(
                KeywordAdsMetric.domain == clean,
                KeywordAdsMetric.location == loc,
                KeywordAdsMetric.language == lang,
            )
        )
    ).scalars().all()

    by_norm: dict[str, MatrixAdsMetrics] = {}
    latest_ts: str | None = None
    for r in rows:
        if r.fetched_at and (latest_ts is None or r.fetched_at > latest_ts):
            latest_ts = r.fetched_at
        by_norm[r.keyword_norm] = MatrixAdsMetrics(
            search_volume=r.search_volume,
            competition=r.competition,
            competition_index=r.competition_index,
            cpc_low=r.cpc_low,
            cpc_high=r.cpc_high,
            fetched_at=r.fetched_at,
        )
    return by_norm, latest_ts


async def refresh_matrix_ads_metrics(
    session: AsyncSession,
    domain: str,
    *,
    location: str = "tr",
    language: str = "tr",
) -> MatrixRefreshAdsResponse:
    clean = normalize_domain(domain)
    loc = location.lower().strip() or "tr"
    lang = language.lower().strip() or "tr"

    integ = await vault_service.get_domain_integration(session, clean)
    if not integ.gads_vault_id or not integ.gads_customer_id:
        raise ValidationError("Google Ads metrikleri için Vault kaydı ve Customer ID zorunludur.")

    active_rows = (
        await session.execute(
            select(Keyword.keyword)
            .where(Keyword.domain == clean, Keyword.is_excluded.is_(False))
            .order_by(Keyword.id.asc())
        )
    ).all()
    ranked_rows = (
        await session.execute(
            select(Ranking.keyword).where(Ranking.domain == clean).distinct()
        )
    ).all()
    excluded_low = {
        r[0].strip().lower()
        for r in (
            await session.execute(
                select(Keyword.keyword).where(
                    Keyword.domain == clean, Keyword.is_excluded.is_(True)
                )
            )
        ).all()
    }

    keywords_by_norm: dict[str, str] = {}
    for (kw,) in list(active_rows) + list(ranked_rows):
        k = (kw or "").strip()
        if k and k.lower() not in excluded_low and k.lower() not in keywords_by_norm:
            keywords_by_norm[k.lower()] = k

    if not keywords_by_norm:
        raise ValidationError("Metrik çekilecek aktif anahtar kelime bulunamadı.")

    async def _load(sid: int) -> dict[str, Any] | None:
        return await vault_service.get_secret_decrypted(session, sid)

    async def _verify(sid: int, ok: bool, err: str | None) -> None:
        await vault_service.mark_verified(session, sid, ok, err)

    try:
        fetched_map = await fetch_keyword_historical_metrics(
            vault_id=integ.gads_vault_id,
            customer_id=integ.gads_customer_id,
            keywords=list(keywords_by_norm.values()),
            load_secret=_load,
            mark_verified=_verify,
            location_code=loc,
            language_code=lang,
            login_customer_id=integ.gads_login_customer_id,
        )
    except Exception as exc:
        raise AppError(str(exc), status_code=400) from exc

    existing_rows = (
        await session.execute(
            select(KeywordAdsMetric).where(
                KeywordAdsMetric.domain == clean,
                KeywordAdsMetric.location == loc,
                KeywordAdsMetric.language == lang,
            )
        )
    ).scalars().all()
    existing_by_norm = {r.keyword_norm: r for r in existing_rows}

    now = _now_str()
    matched = 0
    for norm, original in keywords_by_norm.items():
        data = fetched_map.get(norm)
        if data is not None and (
            data.get("search_volume") is not None
            or data.get("competition") is not None
            or data.get("cpc_low") is not None
            or data.get("cpc_high") is not None
        ):
            matched += 1

        row = existing_by_norm.get(norm)
        if row is None:
            row = KeywordAdsMetric(
                domain=clean,
                keyword=original,
                keyword_norm=norm,
                location=loc,
                language=lang,
            )
            session.add(row)

        row.keyword = original
        row.search_volume = data.get("search_volume") if data else None
        row.competition = data.get("competition") if data else None
        row.competition_index = data.get("competition_index") if data else None
        row.cpc_low = data.get("cpc_low") if data else None
        row.cpc_high = data.get("cpc_high") if data else None
        row.fetched_at = now

    await session.commit()
    return MatrixRefreshAdsResponse(
        success=True,
        domain=clean,
        total_keywords=len(keywords_by_norm),
        matched_count=matched,
        fetched_at=now,
    )
