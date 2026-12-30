"""SQLite-backed TTL cache for external SERP and Google API queries."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.models import ExternalQueryCache


def _iso_utc(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def make_cache_key(namespace: str, params: dict[str, Any]) -> str:
    canonical = json.dumps(params, sort_keys=True, ensure_ascii=False, default=str)
    digest = hashlib.sha256(f"{namespace}:{canonical}".encode()).hexdigest()
    return f"{namespace}:{digest[:48]}"


async def prune_expired_cache(session: AsyncSession) -> int:
    now_iso = _iso_utc(datetime.now(UTC))
    res = await session.execute(
        delete(ExternalQueryCache).where(ExternalQueryCache.expires_at <= now_iso)
    )
    await session.commit()
    return int(getattr(res, "rowcount", 0) or 0)


async def get_cached_payload(session: AsyncSession, cache_key: str) -> dict[str, Any] | None:
    row = await session.get(ExternalQueryCache, cache_key)
    if row is None:
        return None
    now_iso = _iso_utc(datetime.now(UTC))
    if row.expires_at <= now_iso:
        await session.delete(row)
        await session.commit()
        return None
    try:
        parsed = json.loads(row.payload_json)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


async def set_cached_payload(
    session: AsyncSession,
    *,
    cache_key: str,
    namespace: str,
    payload: dict[str, Any],
    ttl_seconds: int,
) -> None:
    if ttl_seconds <= 0:
        return
    now = datetime.now(UTC)
    now_iso = _iso_utc(now)
    exp_iso = _iso_utc(now + timedelta(seconds=ttl_seconds))
    raw = json.dumps(payload, ensure_ascii=False, default=str)

    row = await session.get(ExternalQueryCache, cache_key)
    if row is None:
        row = ExternalQueryCache(
            cache_key=cache_key,
            namespace=namespace,
            payload_json=raw,
            expires_at=exp_iso,
            created_at=now_iso,
        )
        session.add(row)
    else:
        row.payload_json = raw
        row.expires_at = exp_iso
        row.created_at = now_iso
    await session.commit()


async def get_or_compute(
    session: AsyncSession,
    *,
    namespace: str,
    params: dict[str, Any],
    ttl_seconds: int,
    force_refresh: bool,
    fetcher: Callable[[], Awaitable[dict[str, Any]]],
) -> tuple[dict[str, Any], bool]:
    """Return ``(payload, cache_hit)``, caching fresh results in SQLite."""
    cache_key = make_cache_key(namespace, params)
    if not force_refresh and ttl_seconds > 0:
        cached = await get_cached_payload(session, cache_key)
        if cached is not None:
            return cached, True

    fresh = await fetcher()
    await set_cached_payload(
        session,
        cache_key=cache_key,
        namespace=namespace,
        payload=fresh,
        ttl_seconds=ttl_seconds,
    )
    return fresh, False
