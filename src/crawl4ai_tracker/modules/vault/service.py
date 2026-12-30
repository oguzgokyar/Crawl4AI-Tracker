"""Async Vault, Domain Integration, and Google Custom Search API Pool service."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ...adapters.browser.serper_api import test_serper_key
from ...core.domain import normalize_domain
from ...core.exceptions import NotFoundError, ValidationError
from ...core.models import DomainIntegration, GoogleApiKey, VaultSecret
from ...core.security import (
    VALID_PROVIDERS,
    VaultCrypto,
    build_safe_summary,
    mask_secret,
    normalize_provider_payload,
)
from .schemas import (
    DomainIntegrationOut,
    DomainIntegrationUpdate,
    GoogleApiKeyCreate,
    GoogleApiKeyOut,
    GoogleApiPoolResponse,
    VaultSecretCreate,
    VaultSecretOut,
    VaultSecretUpdate,
    VaultStatusResponse,
)

crypto = VaultCrypto()


def _now_str() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")


def _today_str() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")


def _row_to_secret_out(row: VaultSecret) -> VaultSecretOut:
    try:
        meta = json.loads(row.metadata_json or "{}")
    except Exception:
        meta = {}
    try:
        payload = crypto.decrypt_dict(row.encrypted_payload)
        summary = build_safe_summary(row.provider, payload, meta)
    except Exception:
        summary = {**meta, "decrypt_error": True}
    return VaultSecretOut(
        id=row.id,
        name=row.name,
        provider=row.provider,
        status=row.status,
        summary=summary,
        last_verified_at=row.last_verified_at,
        last_error=row.last_error,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


async def get_vault_status(session: AsyncSession) -> VaultStatusResponse:
    total = (await session.execute(select(func.count(VaultSecret.id)))).scalar() or 0
    return VaultStatusResponse(
        key_source=crypto.key_source_label(),
        providers=list(VALID_PROVIDERS),
        total_secrets=int(total),
    )


async def list_secrets(
    session: AsyncSession, provider: str | None = None
) -> list[VaultSecretOut]:
    stmt = select(VaultSecret).order_by(VaultSecret.id.desc())
    if provider:
        stmt = stmt.where(VaultSecret.provider == provider.strip().lower())
    rows = (await session.execute(stmt)).scalars().all()
    return [_row_to_secret_out(r) for r in rows]


async def get_secret_decrypted(session: AsyncSession, secret_id: int) -> dict[str, Any] | None:
    row = await session.get(VaultSecret, secret_id)
    if row is None:
        return None
    payload = crypto.decrypt_dict(row.encrypted_payload)
    try:
        meta = json.loads(row.metadata_json or "{}")
    except Exception:
        meta = {}
    return {
        "id": row.id,
        "name": row.name,
        "provider": row.provider,
        "status": row.status,
        "payload": payload,
        "metadata": meta,
    }


async def create_secret(session: AsyncSession, body: VaultSecretCreate) -> VaultSecretOut:
    provider = body.provider.strip().lower()
    try:
        normalized = normalize_provider_payload(provider, body.payload)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc

    now = _now_str()
    row = VaultSecret(
        name=body.name.strip(),
        provider=provider,
        encrypted_payload=crypto.encrypt_dict(normalized),
        metadata_json=json.dumps(body.metadata or {}, ensure_ascii=False),
        status="active",
        created_at=now,
        updated_at=now,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return _row_to_secret_out(row)


async def update_secret(
    session: AsyncSession, secret_id: int, body: VaultSecretUpdate
) -> VaultSecretOut:
    row = await session.get(VaultSecret, secret_id)
    if row is None:
        raise NotFoundError(f"Vault kaydı bulunamadı (id={secret_id}).")

    if body.name is not None and body.name.strip():
        row.name = body.name.strip()
    if body.payload is not None:
        current_payload = crypto.decrypt_dict(row.encrypted_payload)
        merged = {**current_payload, **{k: v for k, v in body.payload.items() if v not in (None, "")}}
        try:
            normalized = normalize_provider_payload(row.provider, merged)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        row.encrypted_payload = crypto.encrypt_dict(normalized)
    if body.metadata is not None:
        try:
            cur_meta = json.loads(row.metadata_json or "{}")
        except Exception:
            cur_meta = {}
        row.metadata_json = json.dumps({**cur_meta, **body.metadata}, ensure_ascii=False)

    row.updated_at = _now_str()
    await session.commit()
    await session.refresh(row)
    return _row_to_secret_out(row)


async def save_oauth_refresh_token(
    session: AsyncSession, secret_id: int, refresh_token: str, scopes: list[str]
) -> None:
    row = await session.get(VaultSecret, secret_id)
    if row is None:
        return
    current_payload = crypto.decrypt_dict(row.encrypted_payload)
    current_payload["refresh_token"] = refresh_token
    current_payload["scopes"] = scopes
    row.encrypted_payload = crypto.encrypt_dict(current_payload)
    row.status = "active"
    row.updated_at = _now_str()
    await session.commit()


async def mark_verified(
    session: AsyncSession, secret_id: int, ok: bool, error_msg: str | None = None
) -> None:
    row = await session.get(VaultSecret, secret_id)
    if row is None:
        return
    row.status = "active" if ok else "error"
    row.last_verified_at = _now_str()
    row.last_error = None if ok else (error_msg or "Doğrulama başarısız")
    row.updated_at = _now_str()
    await session.commit()


async def delete_secret(session: AsyncSession, secret_id: int) -> bool:
    for col in (
        DomainIntegration.gsc_vault_id,
        DomainIntegration.ga4_vault_id,
        DomainIntegration.gads_vault_id,
        DomainIntegration.llm_vault_id,
    ):
        await session.execute(
            update(DomainIntegration).where(col == secret_id).values({col.key: None})
        )
    res = await session.execute(delete(VaultSecret).where(VaultSecret.id == secret_id))
    await session.commit()
    return int(getattr(res, "rowcount", 0) or 0) > 0


async def get_domain_integration(session: AsyncSession, domain: str) -> DomainIntegrationOut:
    clean = normalize_domain(domain)
    row = await session.get(DomainIntegration, clean)
    if row is None:
        return DomainIntegrationOut(domain=clean)
    return DomainIntegrationOut(
        domain=row.domain,
        gsc_vault_id=row.gsc_vault_id,
        gsc_site_url=row.gsc_site_url or "",
        ga4_vault_id=row.ga4_vault_id,
        ga4_property_id=row.ga4_property_id or "",
        gads_vault_id=row.gads_vault_id,
        gads_customer_id=row.gads_customer_id or "",
        gads_login_customer_id=row.gads_login_customer_id or "",
        llm_vault_id=row.llm_vault_id,
        llm_model=row.llm_model or "",
        updated_at=row.updated_at,
    )


async def save_domain_integration(
    session: AsyncSession, domain: str, body: DomainIntegrationUpdate
) -> DomainIntegrationOut:
    clean = normalize_domain(domain)
    row = await session.get(DomainIntegration, clean)
    now = _now_str()
    if row is None:
        row = DomainIntegration(domain=clean)
        session.add(row)

    row.gsc_vault_id = body.gsc_vault_id
    row.gsc_site_url = body.gsc_site_url.strip()
    row.ga4_vault_id = body.ga4_vault_id
    row.ga4_property_id = body.ga4_property_id.strip()
    row.gads_vault_id = body.gads_vault_id
    row.gads_customer_id = body.gads_customer_id.strip()
    row.gads_login_customer_id = body.gads_login_customer_id.strip()
    row.llm_vault_id = body.llm_vault_id
    row.llm_model = body.llm_model.strip()
    row.updated_at = now
    await session.commit()
    return await get_domain_integration(session, clean)


# ── Serper.dev Google SERP API Pool ─────────────────────────────────────────


async def _reset_daily_google_keys(session: AsyncSession) -> None:
    today = _today_str()
    await session.execute(
        update(GoogleApiKey)
        .where((GoogleApiKey.last_used_date.is_(None)) | (GoogleApiKey.last_used_date != today))
        .values(usage_today=0, last_used_date=today)
    )
    await session.commit()


async def list_google_api_pool(session: AsyncSession) -> GoogleApiPoolResponse:
    await _reset_daily_google_keys(session)
    rows = (await session.execute(select(GoogleApiKey).order_by(GoogleApiKey.id.asc()))).scalars().all()
    safe_keys: list[GoogleApiKeyOut] = []
    total_cap = 0
    total_used = 0
    active_cnt = 0
    for k in rows:
        remaining = max(0, k.daily_limit - k.usage_today)
        if k.is_active:
            active_cnt += 1
            total_cap += k.daily_limit
            total_used += k.usage_today
        safe_keys.append(
            GoogleApiKeyOut(
                id=k.id,
                name=k.name,
                provider="serper",
                api_key_masked=mask_secret(k.api_key),
                daily_limit=k.daily_limit,
                usage_today=k.usage_today,
                remaining=remaining,
                is_active=bool(k.is_active),
                last_error=k.last_error,
                created_at=k.created_at,
            )
        )
    return GoogleApiPoolResponse(
        keys=safe_keys,
        total_keys=len(safe_keys),
        active_keys=active_cnt,
        total_capacity=total_cap,
        total_used=total_used,
        total_remaining=max(0, total_cap - total_used),
    )


async def add_google_api_key(session: AsyncSession, body: GoogleApiKeyCreate) -> int:
    row = GoogleApiKey(
        name=body.name.strip(),
        provider="serper",
        api_key=body.api_key.strip(),
        cx="",
        daily_limit=body.daily_limit,
        usage_today=0,
        last_used_date=_today_str(),
        is_active=True,
        created_at=_now_str(),
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row.id


async def delete_google_api_key(session: AsyncSession, key_id: int) -> bool:
    res = await session.execute(delete(GoogleApiKey).where(GoogleApiKey.id == key_id))
    await session.commit()
    return int(getattr(res, "rowcount", 0) or 0) > 0


async def get_next_available_google_key(session: AsyncSession) -> GoogleApiKey | None:
    await _reset_daily_google_keys(session)
    return (
        await session.execute(
            select(GoogleApiKey)
            .where(
                GoogleApiKey.is_active.is_(True),
                GoogleApiKey.usage_today < GoogleApiKey.daily_limit,
            )
            .order_by(GoogleApiKey.usage_today.asc(), GoogleApiKey.id.asc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def increment_google_key_usage(
    session: AsyncSession, key_id: int, count: int = 1, error_msg: str | None = None
) -> None:
    row = await session.get(GoogleApiKey, key_id)
    if row is None:
        return
    row.usage_today = row.usage_today + count
    row.last_used_date = _today_str()
    row.last_error = error_msg
    await session.commit()


async def test_google_api_key(
    session: AsyncSession,
    key_id: int | None,
    api_key: str | None,
) -> dict[str, Any]:
    if key_id is not None:
        row = await session.get(GoogleApiKey, key_id)
        if row is None:
            raise NotFoundError("Serper.dev API anahtarı bulunamadı.")
        res = await test_serper_key(row.api_key)
        if res.get("success"):
            await increment_google_key_usage(session, key_id, count=1, error_msg=None)
        else:
            await increment_google_key_usage(session, key_id, count=0, error_msg=res.get("message"))
        return res

    if not api_key or len(api_key.strip()) < 5:
        raise ValidationError("Serper.dev API Key zorunludur.")
    return await test_serper_key(api_key)
