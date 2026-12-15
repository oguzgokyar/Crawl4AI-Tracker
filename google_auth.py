"""
Google OAuth 2.0 & Service Account JWT Kimlik Doğrulama Yardımcıları
Ek google-auth / google-ads SDK bağımlılığı olmadan aiohttp + cryptography ile çalışır.
"""

import base64
import json
import secrets
import time
import urllib.parse
from typing import Any, Dict, List, Optional, Tuple

import aiohttp
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

from .vault import vault_manager

GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"

DEFAULT_GOOGLE_SCOPES = [
    "https://www.googleapis.com/auth/webmasters.readonly",
    "https://www.googleapis.com/auth/analytics.readonly",
    "https://www.googleapis.com/auth/adwords",
]

SCOPE_PRESETS = {
    "gsc": ["https://www.googleapis.com/auth/webmasters.readonly"],
    "ga4": ["https://www.googleapis.com/auth/analytics.readonly"],
    "google_ads": ["https://www.googleapis.com/auth/adwords"],
    "all": DEFAULT_GOOGLE_SCOPES,
}

# Bellek içi token ve OAuth state önbelleği
_token_cache: Dict[Tuple[int, Tuple[str, ...]], Tuple[str, float]] = {}
_oauth_pending_states: Dict[str, Dict[str, Any]] = {}


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def create_service_account_jwt(sa_json: Dict[str, Any], scopes: List[str]) -> str:
    """Service Account private_key ile RS256 imzalı OAuth2 JWT assertion üretir."""
    now = int(time.time())
    header = {"alg": "RS256", "typ": "JWT"}
    if sa_json.get("private_key_id"):
        header["kid"] = sa_json["private_key_id"]

    claims = {
        "iss": sa_json["client_email"],
        "scope": " ".join(scopes),
        "aud": sa_json.get("token_uri") or GOOGLE_TOKEN_URL,
        "iat": now,
        "exp": now + 3600,
    }

    signing_input = f"{_b64url(json.dumps(header).encode('utf-8'))}.{_b64url(json.dumps(claims).encode('utf-8'))}"
    private_key = serialization.load_pem_private_key(
        sa_json["private_key"].encode("utf-8"),
        password=None,
    )
    signature = private_key.sign(
        signing_input.encode("ascii"),
        padding.PKCS1v15(),
        hashes.SHA256(),
    )
    return f"{signing_input}.{_b64url(signature)}"


def build_oauth_authorize_url(
    vault_id: int,
    redirect_uri: str,
    scopes: Optional[List[str]] = None,
) -> str:
    """Vault'taki OAuth Client için Google yetkilendirme URL'si üretir."""
    secret = vault_manager.get_secret_decrypted(vault_id)
    if not secret:
        raise ValueError("Vault kaydı bulunamadı.")

    payload = secret["payload"]
    if secret["provider"] == "google_ads" and payload.get("oauth_vault_id"):
        return build_oauth_authorize_url(int(payload["oauth_vault_id"]), redirect_uri, scopes)

    client_id = (payload.get("client_id") or "").strip()
    if not client_id:
        raise ValueError("OAuth Client ID tanımlı değil.")

    chosen_scopes = scopes or DEFAULT_GOOGLE_SCOPES
    state = secrets.token_urlsafe(24)
    _oauth_pending_states[state] = {
        "vault_id": vault_id,
        "redirect_uri": redirect_uri,
        "scopes": chosen_scopes,
        "created_at": time.time(),
    }

    # Eski state'leri temizle (15 dk)
    cutoff = time.time() - 900
    for k in [k for k, v in _oauth_pending_states.items() if v["created_at"] < cutoff]:
        _oauth_pending_states.pop(k, None)

    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(chosen_scopes),
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
    }
    return f"{GOOGLE_AUTH_URL}?{urllib.parse.urlencode(params)}"


async def exchange_oauth_code(state: str, code: str) -> Dict[str, Any]:
    """OAuth callback kodunu access_token + refresh_token'a çevirir ve Vault'a kaydeder."""
    pending = _oauth_pending_states.pop(state, None)
    if not pending:
        raise ValueError("Geçersiz veya süresi dolmuş OAuth state anahtarı.")

    vault_id = int(pending["vault_id"])
    secret = vault_manager.get_secret_decrypted(vault_id)
    if not secret:
        raise ValueError("İlgili Vault kaydı artık mevcut değil.")

    payload = secret["payload"]
    form = {
        "code": code,
        "client_id": payload["client_id"],
        "client_secret": payload["client_secret"],
        "redirect_uri": pending["redirect_uri"],
        "grant_type": "authorization_code",
    }

    async with aiohttp.ClientSession() as session:
        async with session.post(GOOGLE_TOKEN_URL, data=form, timeout=aiohttp.ClientTimeout(total=20)) as resp:
            body = await resp.json(content_type=None)
            if resp.status != 200:
                err_desc = body.get("error_description") or body.get("error") or str(body)
                vault_manager.mark_verified(vault_id, False, f"OAuth hatası: {err_desc}")
                raise RuntimeError(f"Google OAuth token değişimi başarısız: {err_desc}")

    refresh_token = body.get("refresh_token") or payload.get("refresh_token")
    if not refresh_token:
        raise RuntimeError("Google refresh_token dönmedi. Lütfen uygulama izinlerini kaldırıp tekrar yetkilendirin.")

    vault_manager.update_secret(
        vault_id,
        payload={"refresh_token": refresh_token, "scopes": pending["scopes"]},
        status="active",
    )
    vault_manager.mark_verified(vault_id, True)
    invalidate_token_cache(vault_id)

    return {
        "vault_id": vault_id,
        "scopes": pending["scopes"],
        "has_refresh_token": True,
    }


def invalidate_token_cache(vault_id: int) -> None:
    for key in [k for k in _token_cache if k[0] == vault_id]:
        _token_cache.pop(key, None)


async def get_google_access_token(
    vault_id: int,
    scopes: Optional[List[str]] = None,
    force_refresh: bool = False,
) -> str:
    """Vault ID için geçerli bir Google access_token döner (OAuth refresh veya Service Account JWT)."""
    secret = vault_manager.get_secret_decrypted(vault_id)
    if not secret:
        raise ValueError(f"Vault kaydı bulunamadı (id={vault_id}).")

    provider = secret["provider"]
    payload = secret["payload"]

    if provider == "google_ads" and payload.get("oauth_vault_id"):
        return await get_google_access_token(int(payload["oauth_vault_id"]), scopes=scopes, force_refresh=force_refresh)

    use_scopes = tuple(sorted(scopes or DEFAULT_GOOGLE_SCOPES))
    cache_key = (vault_id, use_scopes)
    now = time.time()
    if not force_refresh and cache_key in _token_cache:
        tok, exp = _token_cache[cache_key]
        if exp - now > 60:
            return tok

    if provider == "google_service_account":
        sa_json = payload.get("service_account_json") or {}
        assertion = create_service_account_jwt(sa_json, list(use_scopes))
        token_url = sa_json.get("token_uri") or GOOGLE_TOKEN_URL
        form = {
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
            "assertion": assertion,
        }
    elif provider in ("google_oauth", "google_ads"):
        refresh_token = (payload.get("refresh_token") or "").strip()
        if not refresh_token:
            raise ValueError("Bu Google hesabı henüz OAuth ile yetkilendirilmemiş (refresh_token eksik).")
        token_url = GOOGLE_TOKEN_URL
        form = {
            "client_id": payload["client_id"],
            "client_secret": payload["client_secret"],
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        }
    else:
        raise ValueError(f"'{provider}' sağlayıcısı Google API erişimi için kullanılamaz.")

    async with aiohttp.ClientSession() as session:
        async with session.post(token_url, data=form, timeout=aiohttp.ClientTimeout(total=20)) as resp:
            data = await resp.json(content_type=None)
            if resp.status != 200 or not data.get("access_token"):
                err = data.get("error_description") or data.get("error") or f"HTTP {resp.status}"
                vault_manager.mark_verified(vault_id, False, err)
                raise RuntimeError(f"Google access token alınamadı: {err}")

    access_token = data["access_token"]
    expires_in = int(data.get("expires_in", 3600))
    _token_cache[cache_key] = (access_token, now + expires_in)
    return access_token


def get_google_ads_credentials(vault_id: int) -> Dict[str, Any]:
    """Google Ads kaydından developer_token, login_customer_id ve token için kullanılacak vault_id'yi döner."""
    secret = vault_manager.get_secret_decrypted(vault_id)
    if not secret:
        raise ValueError(f"Google Ads Vault kaydı bulunamadı (id={vault_id}).")
    if secret["provider"] != "google_ads":
        raise ValueError("Seçilen Vault kaydı Google Ads sağlayıcısı değil.")
    payload = secret["payload"]
    oauth_vault_id = int(payload["oauth_vault_id"]) if payload.get("oauth_vault_id") else vault_id
    return {
        "developer_token": payload.get("developer_token", ""),
        "login_customer_id": (payload.get("login_customer_id") or "").replace("-", "").strip(),
        "oauth_vault_id": oauth_vault_id,
    }
