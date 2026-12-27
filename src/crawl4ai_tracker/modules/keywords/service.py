"""Keyword pool & multi-source discovery service."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ...adapters.connectors.ga4 import fetch_ga4_insights
from ...adapters.connectors.google_ads import fetch_ads_search_terms, generate_keyword_ideas
from ...adapters.connectors.gsc import fetch_gsc_keywords
from ...adapters.connectors.llm_client import analyze_site_with_llm
from ...adapters.connectors.llm_relevance import score_keywords_relevance
from ...core.domain import normalize_domain
from ...core.exceptions import AppError, ValidationError
from ...core.models import Keyword, KeywordDiscovery, Project
from ..indexnow.client import parse_sitemap_urls
from ..vault import service as vault_service
from .schemas import (
    DiscoverAdsRequest,
    DiscoverGa4Request,
    DiscoverGscRequest,
    DiscoverLlmRequest,
    KeywordDiscoveryItem,
    KeywordPoolOut,
    ScoreRelevanceRequest,
)


def _now_str() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")


def _vault_callbacks(session: AsyncSession):
    async def _load(vid: int):
        return await vault_service.get_secret_decrypted(session, vid)

    async def _verify(vid: int, ok: bool, err: str | None):
        await vault_service.mark_verified(session, vid, ok, err)

    return _load, _verify


async def get_keyword_pool(session: AsyncSession, domain: str) -> KeywordPoolOut:
    clean = normalize_domain(domain)
    rows = (
        await session.execute(
            select(Keyword.keyword, Keyword.is_excluded)
            .where(Keyword.domain == clean)
            .order_by(Keyword.id.asc())
        )
    ).all()
    active = [k for k, ex in rows if not ex]
    excluded = [k for k, ex in rows if ex]
    return KeywordPoolOut(domain=clean, keywords=active, excluded=excluded)


async def save_keyword_pool(
    session: AsyncSession,
    domain: str,
    *,
    keywords: list[str] | None = None,
    excluded: list[str] | None = None,
) -> KeywordPoolOut:
    clean = normalize_domain(domain)
    now = _now_str()
    if (await session.execute(select(Project).where(Project.domain == clean))).scalar_one_or_none() is None:
        session.add(Project(domain=clean, created_at=now))

    if keywords is not None:
        await session.execute(
            delete(Keyword).where(Keyword.domain == clean, Keyword.is_excluded.is_(False))
        )
        seen: set[str] = set()
        for kw in keywords:
            k = kw.strip()
            if k and k.lower() not in seen:
                seen.add(k.lower())
                # Ensure not duplicated in excluded
                await session.execute(
                    delete(Keyword).where(
                        Keyword.domain == clean, Keyword.keyword == k, Keyword.is_excluded.is_(True)
                    )
                )
                session.add(Keyword(domain=clean, keyword=k, is_excluded=False, created_at=now))

    if excluded is not None:
        await session.execute(
            delete(Keyword).where(Keyword.domain == clean, Keyword.is_excluded.is_(True))
        )
        seen_ex: set[str] = set()
        for kw in excluded:
            k = kw.strip()
            if k and k.lower() not in seen_ex:
                seen_ex.add(k.lower())
                await session.execute(
                    delete(Keyword).where(
                        Keyword.domain == clean, Keyword.keyword == k, Keyword.is_excluded.is_(False)
                    )
                )
                session.add(Keyword(domain=clean, keyword=k, is_excluded=True, created_at=now))

    await session.commit()
    return await get_keyword_pool(session, clean)


async def _save_discoveries(
    session: AsyncSession, domain: str, source: str, payloads: list[dict[str, Any]]
) -> int:
    clean = normalize_domain(domain)
    src = source.lower().strip()
    now = _now_str()
    saved = 0
    for item in payloads:
        kw = str(item.get("keyword") or "").strip()
        if not kw:
            continue
        incoming_metrics = dict(item.get("metrics") or {})
        existing = (
            await session.execute(
                select(KeywordDiscovery).where(
                    KeywordDiscovery.domain == clean,
                    KeywordDiscovery.keyword == kw,
                    KeywordDiscovery.source == src,
                )
            )
        ).scalar_one_or_none()
        if existing:
            try:
                old_metrics = json.loads(existing.metrics_json or "{}")
            except Exception:
                old_metrics = {}
            for keep_key in ("relevance_score", "relevance_reason", "relevance_scored_at"):
                if keep_key in old_metrics and keep_key not in incoming_metrics:
                    incoming_metrics[keep_key] = old_metrics[keep_key]
            existing.metrics_json = json.dumps(incoming_metrics, ensure_ascii=False)
            existing.discovered_at = now
        else:
            session.add(
                KeywordDiscovery(
                    domain=clean,
                    keyword=kw,
                    source=src,
                    metrics_json=json.dumps(incoming_metrics, ensure_ascii=False),
                    status="candidate",
                    discovered_at=now,
                )
            )
        saved += 1
    await session.commit()
    return saved


async def list_discoveries(
    session: AsyncSession, domain: str, source: str = "all", status: str = "all"
) -> list[KeywordDiscoveryItem]:
    clean = normalize_domain(domain)
    stmt = select(KeywordDiscovery).where(KeywordDiscovery.domain == clean)
    if source and source != "all":
        stmt = stmt.where(KeywordDiscovery.source == source.lower().strip())
    if status and status != "all":
        stmt = stmt.where(KeywordDiscovery.status == status.lower().strip())
    rows = (
        await session.execute(stmt.order_by(KeywordDiscovery.discovered_at.desc(), KeywordDiscovery.id.desc()).limit(1000))
    ).scalars().all()

    pool = await get_keyword_pool(session, clean)
    active_set = {k.lower() for k in pool.keywords}
    excl_set = {k.lower() for k in pool.excluded}

    out: list[KeywordDiscoveryItem] = []
    for r in rows:
        try:
            metrics = json.loads(r.metrics_json or "{}")
        except Exception:
            metrics = {}
        low = r.keyword.lower()
        in_act = low in active_set
        in_exc = low in excl_set
        out.append(
            KeywordDiscoveryItem(
                id=r.id,
                domain=r.domain,
                keyword=r.keyword,
                source=r.source,
                metrics=metrics,
                status=r.status,
                discovered_at=r.discovered_at,
                in_active=in_act,
                in_excluded=in_exc,
                pool_state="active" if in_act else ("excluded" if in_exc else "new"),
            )
        )
    return out


async def clear_discoveries(session: AsyncSession, domain: str, source: str = "all") -> int:
    clean = normalize_domain(domain)
    stmt = delete(KeywordDiscovery).where(KeywordDiscovery.domain == clean)
    if source and source != "all":
        stmt = stmt.where(KeywordDiscovery.source == source.lower().strip())
    res = await session.execute(stmt)
    await session.commit()
    return int(getattr(res, "rowcount", 0) or 0)


async def run_gsc_discovery(
    session: AsyncSession, domain: str, body: DiscoverGscRequest
) -> dict[str, Any]:
    clean = normalize_domain(domain)
    integ = await vault_service.get_domain_integration(session, clean)
    vault_id = body.vault_id or integ.gsc_vault_id
    site_url = (body.site_url or integ.gsc_site_url or f"sc-domain:{clean}").strip()
    if not vault_id:
        raise ValidationError("Search Console için Vault hesabı seçilmelidir.")

    load_secret, mark_verified = _vault_callbacks(session)
    try:
        items = await fetch_gsc_keywords(
            vault_id=vault_id,
            site_url=site_url,
            load_secret=load_secret,
            mark_verified=mark_verified,
            days=body.days,
            row_limit=body.row_limit,
            min_impressions=body.min_impressions,
            filter_mode=body.filter_mode,
        )
    except Exception as exc:
        raise AppError(str(exc), status_code=400) from exc

    await _save_discoveries(session, clean, "gsc", [it.to_api_dict() for it in items])
    rows = await list_discoveries(session, clean, source="gsc")
    return {"success": True, "source": "gsc", "fetched_count": len(items), "discoveries": rows}


async def run_ga4_discovery(
    session: AsyncSession, domain: str, body: DiscoverGa4Request
) -> dict[str, Any]:
    clean = normalize_domain(domain)
    integ = await vault_service.get_domain_integration(session, clean)
    vault_id = body.vault_id or integ.ga4_vault_id
    prop_id = (body.property_id or integ.ga4_property_id or "").strip()
    if not vault_id or not prop_id:
        raise ValidationError("GA4 için Vault hesabı ve Property ID zorunludur.")

    load_secret, mark_verified = _vault_callbacks(session)
    try:
        res = await fetch_ga4_insights(
            vault_id=vault_id,
            property_id=prop_id,
            load_secret=load_secret,
            mark_verified=mark_verified,
            days=body.days,
            limit=body.limit,
        )
    except Exception as exc:
        raise AppError(str(exc), status_code=400) from exc

    items = res["keywords"]
    await _save_discoveries(session, clean, "ga4", [it.to_api_dict() for it in items])
    rows = await list_discoveries(session, clean, source="ga4")
    return {
        "success": True,
        "source": "ga4",
        "fetched_count": len(items),
        "top_landing_pages": res["top_landing_pages"],
        "discoveries": rows,
    }


async def run_ads_discovery(
    session: AsyncSession, domain: str, body: DiscoverAdsRequest
) -> dict[str, Any]:
    clean = normalize_domain(domain)
    integ = await vault_service.get_domain_integration(session, clean)
    vault_id = body.vault_id or integ.gads_vault_id
    customer_id = (body.customer_id or integ.gads_customer_id or "").strip()
    login_cid = (body.login_customer_id or integ.gads_login_customer_id or "").strip()
    if not vault_id or not customer_id:
        raise ValidationError("Google Ads için Vault kaydı ve Customer ID zorunludur.")

    load_secret, mark_verified = _vault_callbacks(session)
    try:
        if body.mode == "search_terms":
            items = await fetch_ads_search_terms(
                vault_id=vault_id,
                customer_id=customer_id,
                load_secret=load_secret,
                mark_verified=mark_verified,
                days=body.days,
                limit=body.limit,
                login_customer_id=login_cid,
            )
        else:
            items = await generate_keyword_ideas(
                vault_id=vault_id,
                customer_id=customer_id,
                load_secret=load_secret,
                mark_verified=mark_verified,
                domain_url=body.domain_url or clean,
                seed_keywords=body.seed_keywords,
                location_code=body.location,
                language_code=body.language,
                limit=body.limit,
                login_customer_id=login_cid,
            )
    except Exception as exc:
        raise AppError(str(exc), status_code=400) from exc

    await _save_discoveries(session, clean, "google_ads", [it.to_api_dict() for it in items])
    rows = await list_discoveries(session, clean, source="google_ads")
    return {"success": True, "source": "google_ads", "fetched_count": len(items), "discoveries": rows}


async def run_llm_discovery(
    session: AsyncSession, domain: str, body: DiscoverLlmRequest
) -> dict[str, Any]:
    clean = normalize_domain(domain)
    integ = await vault_service.get_domain_integration(session, clean)
    vault_id = body.vault_id or integ.llm_vault_id
    if not vault_id:
        raise ValidationError("LLM taraması için CLIProxyAPI Vault profili seçilmelidir.")

    pool = await get_keyword_pool(session, clean)
    load_secret, mark_verified = _vault_callbacks(session)
    try:
        res = await analyze_site_with_llm(
            vault_id=vault_id,
            domain=clean,
            load_secret=load_secret,
            mark_verified=mark_verified,
            sitemap_parser=parse_sitemap_urls,
            max_pages=body.max_pages,
            sitemap_url=body.sitemap_url,
            priority_paths=body.priority_paths,
            existing_keywords=pool.keywords,
            excluded_keywords=pool.excluded,
            language=body.language,
            model=(body.model or integ.llm_model or "").strip() or None,
            target_count=body.target_count,
            extra_instructions=body.extra_instructions,
        )
    except Exception as exc:
        raise AppError(str(exc), status_code=400) from exc

    items = res["keywords"]
    await _save_discoveries(session, clean, "llm", [it.to_api_dict() for it in items])
    rows = await list_discoveries(session, clean, source="llm")
    return {
        "success": True,
        "source": "llm",
        "model": res["model"],
        "pages_scanned": res["pages_scanned"],
        "fetched_count": len(items),
        "discoveries": rows,
    }


async def run_relevance_scoring(
    session: AsyncSession, domain: str, body: ScoreRelevanceRequest
) -> dict[str, Any]:
    clean = normalize_domain(domain)
    src = body.source.lower().strip() or "gsc"
    integ = await vault_service.get_domain_integration(session, clean)
    vault_id = body.vault_id or integ.llm_vault_id
    if not vault_id:
        raise ValidationError("Alaka puanlaması için CLIProxyAPI Vault profili seçilmelidir.")

    disc_rows = (
        await session.execute(
            select(KeywordDiscovery)
            .where(KeywordDiscovery.domain == clean, KeywordDiscovery.source == src)
            .order_by(KeywordDiscovery.id.asc())
        )
    ).scalars().all()
    if not disc_rows:
        raise ValidationError("Önce bu kaynak için anahtar kelime verisi çekmelisiniz.")

    target_rows: list[KeywordDiscovery] = []
    for row in disc_rows:
        if body.only_unscored:
            try:
                m = json.loads(row.metrics_json or "{}")
            except Exception:
                m = {}
            if m.get("relevance_score") is not None:
                continue
        target_rows.append(row)

    if not target_rows:
        rows_out = await list_discoveries(session, clean, source=src)
        return {
            "success": True,
            "source": src,
            "model": (body.model or integ.llm_model or "").strip(),
            "scored_count": 0,
            "total_candidates": len(disc_rows),
            "batches_used": 0,
            "discoveries": rows_out,
        }

    pool = await get_keyword_pool(session, clean)
    load_secret, mark_verified = _vault_callbacks(session)
    try:
        res = await score_keywords_relevance(
            vault_id=vault_id,
            domain=clean,
            keywords=[r.keyword for r in target_rows],
            load_secret=load_secret,
            mark_verified=mark_verified,
            existing_keywords=pool.keywords,
            business_context=body.business_context,
            model=(body.model or integ.llm_model or "").strip() or None,
            batch_size=body.batch_size,
        )
    except Exception as exc:
        raise AppError(str(exc), status_code=400) from exc

    scores_map: dict[str, dict[str, Any]] = res["scores"]
    now = _now_str()
    scored_count = 0
    for row in target_rows:
        hit = scores_map.get(row.keyword.lower())
        if not hit:
            continue
        try:
            metrics = json.loads(row.metrics_json or "{}")
        except Exception:
            metrics = {}
        metrics["relevance_score"] = hit["score"]
        if hit.get("reason"):
            metrics["relevance_reason"] = hit["reason"]
        metrics["relevance_scored_at"] = now
        row.metrics_json = json.dumps(metrics, ensure_ascii=False)
        scored_count += 1

    await session.commit()
    rows_out = await list_discoveries(session, clean, source=src)
    return {
        "success": True,
        "source": src,
        "model": res["model"],
        "scored_count": scored_count,
        "total_candidates": len(disc_rows),
        "batches_used": res["batches_used"],
        "discoveries": rows_out,
    }


async def apply_discoveries(
    session: AsyncSession, domain: str, action: str, selected: list[str]
) -> dict[str, Any]:
    clean = normalize_domain(domain)
    pool = await get_keyword_pool(session, clean)
    cleaned_sel = [k.strip() for k in selected if k.strip()]
    sel_low = {k.lower() for k in cleaned_sel}

    if action == "add":
        active = list(pool.keywords)
        active_low = {k.lower() for k in active}
        added = 0
        for kw in cleaned_sel:
            if kw.lower() not in active_low:
                active.append(kw)
                active_low.add(kw.lower())
                added += 1
        excluded = [k for k in pool.excluded if k.lower() not in sel_low]
        updated_pool = await save_keyword_pool(session, clean, keywords=active, excluded=excluded)
        await session.execute(
            update(KeywordDiscovery)
            .where(KeywordDiscovery.domain == clean, KeywordDiscovery.keyword.in_(cleaned_sel))
            .values(status="added")
        )
        await session.commit()
        return {"success": True, "action": "add", "applied_count": added, "pool": updated_pool}

    excluded = list(pool.excluded)
    excl_low = {k.lower() for k in excluded}
    for kw in cleaned_sel:
        if kw.lower() not in excl_low:
            excluded.append(kw)
            excl_low.add(kw.lower())
    active = [k for k in pool.keywords if k.lower() not in sel_low]
    updated_pool = await save_keyword_pool(session, clean, keywords=active, excluded=excluded)
    await session.execute(
        update(KeywordDiscovery)
        .where(KeywordDiscovery.domain == clean, KeywordDiscovery.keyword.in_(cleaned_sel))
        .values(status="ignored")
    )
    await session.commit()
    return {"success": True, "action": "exclude", "applied_count": len(cleaned_sel), "pool": updated_pool}
