"""Vault, Google OAuth, Domain Integrations, and Google API Pool routes."""

from __future__ import annotations

import html
import json
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.ext.asyncio import AsyncSession

from ...adapters.browser.google_api_pool import test_google_cse_key
from ...adapters.connectors.ga4 import list_ga4_properties
from ...adapters.connectors.google_ads import list_accessible_customers
from ...adapters.connectors.google_auth import (
    SCOPE_PRESETS,
    build_oauth_authorize_url,
    exchange_oauth_code,
    get_google_access_token,
)
from ...adapters.connectors.gsc import list_gsc_sites
from ...adapters.connectors.llm_client import (
    list_cliproxy_model_entries,
    list_cliproxy_models,
    probe_cliproxy_models,
)
from ...core.exceptions import AppError, NotFoundError
from ..deps import get_db
from . import service
from .schemas import (
    CliproxyModelEntry,
    CliproxyModelsResponse,
    CliproxyProbeRequest,
    DomainIntegrationOut,
    DomainIntegrationUpdate,
    GoogleApiKeyCreate,
    GoogleApiKeyTestRequest,
    GoogleApiPoolResponse,
    VaultSecretCreate,
    VaultSecretOut,
    VaultSecretUpdate,
    VaultStatusResponse,
)

router = APIRouter(tags=["vault"])


def _loaders(db: AsyncSession):
    async def _load(sid: int):
        return await service.get_secret_decrypted(db, sid)

    async def _verify(sid: int, ok: bool, err: str | None):
        await service.mark_verified(db, sid, ok, err)

    return _load, _verify


@router.get("/vault/status", response_model=VaultStatusResponse)
async def vault_status(db: AsyncSession = Depends(get_db)) -> VaultStatusResponse:
    return await service.get_vault_status(db)


@router.get("/vault/secrets", response_model=list[VaultSecretOut])
async def list_secrets(
    provider: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> list[VaultSecretOut]:
    return await service.list_secrets(db, provider=provider)


@router.post("/vault/secrets", response_model=VaultSecretOut, status_code=201)
async def create_secret(
    body: VaultSecretCreate, db: AsyncSession = Depends(get_db)
) -> VaultSecretOut:
    return await service.create_secret(db, body)


@router.put("/vault/secrets/{secret_id}", response_model=VaultSecretOut)
async def update_secret(
    secret_id: int, body: VaultSecretUpdate, db: AsyncSession = Depends(get_db)
) -> VaultSecretOut:
    return await service.update_secret(db, secret_id, body)


@router.delete("/vault/secrets/{secret_id}")
async def delete_secret(secret_id: int, db: AsyncSession = Depends(get_db)) -> dict[str, bool]:
    ok = await service.delete_secret(db, secret_id)
    return {"success": ok}


@router.post("/vault/secrets/{secret_id}/test")
async def test_secret(secret_id: int, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    secret = await service.get_secret_decrypted(db, secret_id)
    if not secret:
        raise NotFoundError("Vault kaydı bulunamadı.")
    load_secret, mark_verified = _loaders(db)
    provider = secret["provider"]
    try:
        if provider == "cliproxy":
            models = await list_cliproxy_models(secret_id, load_secret, mark_verified)
            return {
                "success": True,
                "message": f"CLIProxyAPI bağlantısı başarılı ({len(models)} model).",
                "models": models[:30],
            }
        if provider in ("google_oauth", "google_service_account"):
            token = await get_google_access_token(
                secret_id, load_secret=load_secret, mark_verified=mark_verified, force_refresh=True
            )
            await mark_verified(secret_id, True, None)
            return {"success": True, "message": f"Google erişim jetonu doğrulandı (len={len(token)})."}
        if provider == "google_ads":
            customers = await list_accessible_customers(secret_id, load_secret, mark_verified)
            return {
                "success": True,
                "message": f"Google Ads bağlantısı başarılı ({len(customers)} hesap).",
                "customers": customers,
            }
        if provider == "google_custom_search":
            p = secret["payload"]
            res = await test_google_cse_key(p["api_key"], p["cx"])
            await mark_verified(secret_id, bool(res.get("success")), None if res.get("success") else res.get("message"))
            return res
        raise AppError(f"Test desteklenmiyor: {provider}")
    except AppError:
        raise
    except Exception as exc:
        await mark_verified(secret_id, False, str(exc))
        raise AppError(str(exc), status_code=400) from exc


@router.get("/vault/google/auth-url/{secret_id}")
async def google_auth_url(
    secret_id: int,
    request: Request,
    scope: str = Query(default="all"),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    load_secret, _ = _loaders(db)
    scopes = SCOPE_PRESETS.get(scope.lower(), SCOPE_PRESETS["all"])
    proto = request.headers.get("x-forwarded-proto", request.url.scheme)
    host = request.headers.get("x-forwarded-host", request.headers.get("host", "localhost:8080"))
    redirect_uri = f"{proto}://{host}/api/v1/vault/google/callback"
    try:
        url = await build_oauth_authorize_url(secret_id, redirect_uri, load_secret, scopes)
        return {"success": True, "auth_url": url, "redirect_uri": redirect_uri}
    except Exception as exc:
        raise AppError(str(exc), status_code=400) from exc


@router.get("/vault/google/callback", response_class=HTMLResponse)
async def google_oauth_callback(
    state: str = "",
    code: str = "",
    error: str = "",
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    if error:
        return HTMLResponse(
            f"<html><body style='font-family:sans-serif;background:#09090b;color:#f87171;padding:32px'>"
            f"<h2>Google Yetkilendirme İptal Edildi</h2><p>{html.escape(error)}</p></body></html>",
            status_code=400,
        )
    load_secret, mark_verified = _loaders(db)

    async def _save_refresh(vid: int, tok: str, sc: list[str]) -> None:
        await service.save_oauth_refresh_token(db, vid, tok, sc)

    try:
        res = await exchange_oauth_code(state, code, load_secret, _save_refresh, mark_verified)
        payload_js = json.dumps({"type": "google_oauth_done", "success": True, **res})
        return HTMLResponse(
            f"""<!doctype html><html><body style="font-family:sans-serif;background:#09090b;color:#e4e4e7;padding:32px;text-align:center">
            <h2 style="color:#34d399">Google OAuth Bağlantısı Başarılı</h2>
            <p>Refresh token güvenle Vault kasasına kaydedildi. Bu pencereyi kapatabilirsiniz.</p>
            <script>if (window.opener) {{ window.opener.postMessage({payload_js}, '*'); setTimeout(() => window.close(), 1200); }}</script>
            </body></html>"""
        )
    except Exception as exc:
        return HTMLResponse(
            f"<html><body style='font-family:sans-serif;background:#09090b;color:#f87171;padding:32px'>"
            f"<h2>OAuth Hatası</h2><p>{html.escape(str(exc))}</p></body></html>",
            status_code=400,
        )


@router.post("/vault/cliproxy/probe-models", response_model=CliproxyModelsResponse)
async def probe_cliproxy(body: CliproxyProbeRequest) -> CliproxyModelsResponse:
    try:
        entries = await probe_cliproxy_models(body.base_url, body.api_key)
        return CliproxyModelsResponse(
            success=True,
            models=[e["id"] for e in entries],
            entries=[CliproxyModelEntry(**e) for e in entries],
        )
    except Exception as exc:
        raise AppError(str(exc), status_code=400) from exc


@router.get("/vault/cliproxy/{secret_id}/models", response_model=CliproxyModelsResponse)
async def cliproxy_models(
    secret_id: int, db: AsyncSession = Depends(get_db)
) -> CliproxyModelsResponse:
    load_secret, mark_verified = _loaders(db)
    try:
        entries = await list_cliproxy_model_entries(secret_id, load_secret, mark_verified)
        return CliproxyModelsResponse(
            success=True,
            models=[e["id"] for e in entries],
            entries=[CliproxyModelEntry(**e) for e in entries],
        )
    except Exception as exc:
        raise AppError(str(exc), status_code=400) from exc


@router.get("/vault/google/{secret_id}/gsc-sites")
async def gsc_sites(secret_id: int, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    load_secret, mark_verified = _loaders(db)
    try:
        return {"success": True, "sites": await list_gsc_sites(secret_id, load_secret, mark_verified)}
    except Exception as exc:
        raise AppError(str(exc), status_code=400) from exc


@router.get("/vault/google/{secret_id}/ga4-properties")
async def ga4_properties(secret_id: int, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    load_secret, mark_verified = _loaders(db)
    try:
        return {
            "success": True,
            "properties": await list_ga4_properties(secret_id, load_secret, mark_verified),
        }
    except Exception as exc:
        raise AppError(str(exc), status_code=400) from exc


@router.get("/vault/google/{secret_id}/ads-customers")
async def ads_customers(secret_id: int, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    load_secret, mark_verified = _loaders(db)
    try:
        return {
            "success": True,
            "customers": await list_accessible_customers(secret_id, load_secret, mark_verified),
        }
    except Exception as exc:
        raise AppError(str(exc), status_code=400) from exc


@router.get("/projects/{domain}/integrations", response_model=DomainIntegrationOut)
async def get_integration(
    domain: str, db: AsyncSession = Depends(get_db)
) -> DomainIntegrationOut:
    return await service.get_domain_integration(db, domain)


@router.put("/projects/{domain}/integrations", response_model=DomainIntegrationOut)
async def save_integration(
    domain: str, body: DomainIntegrationUpdate, db: AsyncSession = Depends(get_db)
) -> DomainIntegrationOut:
    return await service.save_domain_integration(db, domain, body)


@router.get("/settings/google-keys", response_model=GoogleApiPoolResponse)
async def list_google_keys(db: AsyncSession = Depends(get_db)) -> GoogleApiPoolResponse:
    return await service.list_google_api_pool(db)


@router.post("/settings/google-keys", status_code=201)
async def add_google_key(
    body: GoogleApiKeyCreate, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    key_id = await service.add_google_api_key(db, body)
    return {"success": True, "id": key_id}


@router.post("/settings/google-keys/test")
async def test_google_key(
    body: GoogleApiKeyTestRequest, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    return await service.test_google_api_key(db, body.id, body.api_key, body.cx)


@router.delete("/settings/google-keys/{key_id}")
async def delete_google_key(key_id: int, db: AsyncSession = Depends(get_db)) -> dict[str, bool]:
    ok = await service.delete_google_api_key(db, key_id)
    return {"success": ok}
