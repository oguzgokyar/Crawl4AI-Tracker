"""Zero-Secret integration gateway for GSC, GA4, and Google Ads analytics queries."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...adapters.connectors.ga4 import query_ga4_report
from ...adapters.connectors.google_ads import (
    fetch_ads_campaigns,
    fetch_ads_search_terms,
    fetch_keyword_historical_metrics,
    generate_keyword_ideas,
)
from ...adapters.connectors.gsc import query_gsc_analytics
from ...core.config import Settings, get_settings
from ...core.domain import normalize_domain
from ...core.exceptions import AppError, ValidationError
from ...core.models import DomainIntegration
from ..vault import service as vault_service
from .cache import get_or_compute
from .schemas import (
    AgentGa4QueryRequest,
    AgentGoogleAdsQueryRequest,
    AgentGscQueryRequest,
    AgentKeywordMetricsRequest,
)


def _vault_callbacks(session: AsyncSession):
    async def _load(sid: int) -> dict[str, Any] | None:
        return await vault_service.get_secret_decrypted(session, sid)

    async def _verify(sid: int, ok: bool, err: str | None) -> None:
        await vault_service.mark_verified(session, sid, ok, err)

    return _load, _verify


async def resolve_ads_binding(
    session: AsyncSession, domain: str | None = None
) -> tuple[int, str, str]:
    """Resolve ``(vault_id, customer_id, login_customer_id)`` for a domain or fallback default."""
    if domain and domain.strip():
        clean = normalize_domain(domain)
        integ = await vault_service.get_domain_integration(session, clean)
        if integ.gads_vault_id and integ.gads_customer_id:
            return integ.gads_vault_id, integ.gads_customer_id, integ.gads_login_customer_id
        raise ValidationError(
            f"'{clean}' için Google Ads entegrasyonu bağlı değil. "
            "Ayarlar > Entegrasyonlar üzerinden Google Ads Vault + Customer ID tanımlayın."
        )

    row = (
        await session.execute(
            select(DomainIntegration)
            .where(
                DomainIntegration.gads_vault_id.is_not(None),
                DomainIntegration.gads_customer_id != "",
            )
            .order_by(DomainIntegration.updated_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if row is None or not row.gads_vault_id or not row.gads_customer_id:
        raise ValidationError(
            "Herhangi bir projede bağlı Google Ads entegrasyonu bulunamadı."
        )
    return row.gads_vault_id, row.gads_customer_id, row.gads_login_customer_id


async def run_gsc_query(
    session: AsyncSession,
    domain: str,
    req: AgentGscQueryRequest,
    *,
    settings: Settings | None = None,
) -> dict[str, Any]:
    cfg = settings or get_settings()
    clean = normalize_domain(domain)
    integ = await vault_service.get_domain_integration(session, clean)
    if not integ.gsc_vault_id or not integ.gsc_site_url:
        raise ValidationError(f"'{clean}' için Google Search Console (GSC) entegrasyonu bağlı değil.")

    load_secret, mark_verified = _vault_callbacks(session)
    vault_id = integ.gsc_vault_id
    site_url = integ.gsc_site_url

    params = {
        "domain": clean,
        "site_url": site_url,
        "days": req.days,
        "start_date": req.start_date,
        "end_date": req.end_date,
        "dimensions": sorted(req.dimensions),
        "query_contains": (req.query_contains or "").strip().lower(),
        "page_contains": (req.page_contains or "").strip().lower(),
        "limit": req.limit,
        "compare_previous": req.compare_previous,
    }

    async def _fetch() -> dict[str, Any]:
        try:
            return await query_gsc_analytics(
                vault_id=vault_id,
                site_url=site_url,
                load_secret=load_secret,
                mark_verified=mark_verified,
                days=req.days,
                start_date=req.start_date,
                end_date=req.end_date,
                dimensions=req.dimensions,
                query_contains=req.query_contains,
                page_contains=req.page_contains,
                row_limit=req.limit,
                compare_previous=req.compare_previous,
            )
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        except RuntimeError as exc:
            raise AppError(str(exc), status_code=502) from exc

    data, cached = await get_or_compute(
        session,
        namespace="gsc",
        params=params,
        ttl_seconds=cfg.agent_analytics_cache_ttl,
        force_refresh=req.force_refresh,
        fetcher=_fetch,
    )
    return {"domain": clean, "cached": cached, **data}


async def run_ga4_query(
    session: AsyncSession,
    domain: str,
    req: AgentGa4QueryRequest,
    *,
    settings: Settings | None = None,
) -> dict[str, Any]:
    cfg = settings or get_settings()
    clean = normalize_domain(domain)
    integ = await vault_service.get_domain_integration(session, clean)
    if not integ.ga4_vault_id or not integ.ga4_property_id:
        raise ValidationError(f"'{clean}' için Google Analytics 4 (GA4) entegrasyonu bağlı değil.")

    load_secret, mark_verified = _vault_callbacks(session)
    vault_id = integ.ga4_vault_id
    property_id = integ.ga4_property_id

    params = {
        "domain": clean,
        "property_id": property_id,
        "report": req.report,
        "days": req.days,
        "limit": req.limit,
    }

    async def _fetch() -> dict[str, Any]:
        try:
            return await query_ga4_report(
                vault_id=vault_id,
                property_id=property_id,
                load_secret=load_secret,
                mark_verified=mark_verified,
                report=req.report,
                days=req.days,
                limit=req.limit,
            )
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        except RuntimeError as exc:
            raise AppError(str(exc), status_code=502) from exc

    data, cached = await get_or_compute(
        session,
        namespace="ga4",
        params=params,
        ttl_seconds=cfg.agent_analytics_cache_ttl,
        force_refresh=req.force_refresh,
        fetcher=_fetch,
    )
    return {"domain": clean, "cached": cached, **data}


async def run_google_ads_query(
    session: AsyncSession,
    domain: str,
    req: AgentGoogleAdsQueryRequest,
    *,
    settings: Settings | None = None,
) -> dict[str, Any]:
    cfg = settings or get_settings()
    clean = normalize_domain(domain)
    vault_id, customer_id, login_cid = await resolve_ads_binding(session, clean)
    load_secret, mark_verified = _vault_callbacks(session)

    params = {
        "domain": clean,
        "customer_id": customer_id,
        "report": req.report,
        "days": req.days,
        "limit": req.limit,
        "seed_keywords": [k.strip().lower() for k in req.seed_keywords if k.strip()],
        "domain_url": (req.domain_url or "").strip().lower(),
        "location": req.location.lower().strip(),
        "language": req.language.lower().strip(),
    }

    async def _fetch() -> dict[str, Any]:
        try:
            if req.report == "campaigns":
                rows = await fetch_ads_campaigns(
                    vault_id=vault_id,
                    customer_id=customer_id,
                    load_secret=load_secret,
                    mark_verified=mark_verified,
                    days=req.days,
                    limit=req.limit,
                    login_customer_id=login_cid,
                )
                return {"report": "campaigns", "days": req.days, "row_count": len(rows), "rows": rows}

            if req.report == "keyword_ideas":
                ideas = await generate_keyword_ideas(
                    vault_id=vault_id,
                    customer_id=customer_id,
                    load_secret=load_secret,
                    mark_verified=mark_verified,
                    domain_url=req.domain_url or f"https://{clean}",
                    seed_keywords=req.seed_keywords or None,
                    location_code=req.location,
                    language_code=req.language,
                    limit=req.limit,
                    login_customer_id=login_cid,
                )
                rows = [item.to_api_dict() for item in ideas]
                return {"report": "keyword_ideas", "row_count": len(rows), "rows": rows}

            terms = await fetch_ads_search_terms(
                vault_id=vault_id,
                customer_id=customer_id,
                load_secret=load_secret,
                mark_verified=mark_verified,
                days=req.days,
                limit=req.limit,
                login_customer_id=login_cid,
            )
            rows = [item.to_api_dict() for item in terms]
            return {"report": "search_terms", "days": req.days, "row_count": len(rows), "rows": rows}
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        except RuntimeError as exc:
            raise AppError(str(exc), status_code=502) from exc

    data, cached = await get_or_compute(
        session,
        namespace="gads",
        params=params,
        ttl_seconds=cfg.agent_analytics_cache_ttl,
        force_refresh=req.force_refresh,
        fetcher=_fetch,
    )
    return {"domain": clean, "cached": cached, **data}


async def run_keyword_metrics_query(
    session: AsyncSession,
    req: AgentKeywordMetricsRequest,
    *,
    settings: Settings | None = None,
) -> dict[str, Any]:
    cfg = settings or get_settings()
    clean_kws = [k.strip() for k in req.keywords if k and k.strip()][:50]
    if not clean_kws:
        raise ValidationError("En az bir anahtar kelime zorunludur.")

    vault_id, customer_id, login_cid = await resolve_ads_binding(session, req.domain)
    load_secret, mark_verified = _vault_callbacks(session)
    loc = req.location.lower().strip() or "tr"
    lang = req.language.lower().strip() or "tr"

    params = {
        "customer_id": customer_id,
        "keywords": sorted({k.lower() for k in clean_kws}),
        "location": loc,
        "language": lang,
        "include_ideas": req.include_ideas,
        "ideas_limit": req.ideas_limit if req.include_ideas else 0,
    }

    async def _fetch() -> dict[str, Any]:
        try:
            metrics_map = await fetch_keyword_historical_metrics(
                vault_id=vault_id,
                customer_id=customer_id,
                keywords=clean_kws,
                load_secret=load_secret,
                mark_verified=mark_verified,
                location_code=loc,
                language_code=lang,
                login_customer_id=login_cid,
            )
            items = [
                {"keyword": kw, **(metrics_map.get(kw.lower()) or {})}
                for kw in clean_kws
            ]
            ideas: list[dict[str, Any]] = []
            if req.include_ideas:
                raw_ideas = await generate_keyword_ideas(
                    vault_id=vault_id,
                    customer_id=customer_id,
                    load_secret=load_secret,
                    mark_verified=mark_verified,
                    seed_keywords=clean_kws[:20],
                    location_code=loc,
                    language_code=lang,
                    limit=req.ideas_limit,
                    login_customer_id=login_cid,
                )
                ideas = [it.to_api_dict() for it in raw_ideas]
            return {
                "location": loc,
                "language": lang,
                "count": len(items),
                "metrics": items,
                "ideas": ideas,
            }
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        except RuntimeError as exc:
            raise AppError(str(exc), status_code=502) from exc

    data, cached = await get_or_compute(
        session,
        namespace="ads_metrics",
        params=params,
        ttl_seconds=cfg.agent_ads_metrics_cache_ttl,
        force_refresh=req.force_refresh,
        fetcher=_fetch,
    )
    return {"cached": cached, **data}
