"""Fernet credential encryption and safe UI masking for the Vault."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import os
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from .config import get_settings

VALID_PROVIDERS = (
    "google_oauth",
    "google_service_account",
    "google_ads",
    "cliproxy",
    "google_custom_search",
)

SENSITIVE_KEYS = {
    "client_secret",
    "refresh_token",
    "access_token",
    "developer_token",
    "api_key",
    "private_key",
    "service_account_json",
}


def mask_secret(value: str | None, visible_prefix: int = 4, visible_suffix: int = 4) -> str:
    """Mask sensitive tokens for safe API/UI display."""
    if not value:
        return ""
    text = str(value).strip()
    if len(text) <= visible_prefix + visible_suffix + 2:
        return "••••"
    return f"{text[:visible_prefix]}••••{text[-visible_suffix:]}"


def _derive_fernet_key(raw_key: str) -> bytes:
    raw_bytes = raw_key.strip().encode("utf-8")
    try:
        Fernet(raw_bytes)
        return raw_bytes
    except Exception:
        digest = hashlib.sha256(raw_bytes).digest()
        return base64.urlsafe_b64encode(digest)


def _default_key_path() -> Path:
    db_path = get_settings().resolved_db_path().resolve()
    return db_path.parent / ".vault.key"


class VaultCrypto:
    """Fernet (AES-128-CBC + HMAC-SHA256) envelope encryption for credentials."""

    def __init__(self, master_key: str | None = None, key_path: Path | None = None) -> None:
        self._explicit_key = master_key
        self._key_path = key_path

    def _get_key_source(self) -> tuple[bytes, str]:
        if self._explicit_key:
            return _derive_fernet_key(self._explicit_key), "explicit"
        env_key = os.environ.get("VAULT_MASTER_KEY", "").strip()
        if env_key:
            return _derive_fernet_key(env_key), "env"

        path = self._key_path or _default_key_path()
        if path.exists():
            data = path.read_bytes().strip()
            return _derive_fernet_key(data.decode("utf-8")), f"file:{path}"

        path.parent.mkdir(parents=True, exist_ok=True)
        new_key = Fernet.generate_key()
        path.write_bytes(new_key)
        with contextlib.suppress(OSError):
            os.chmod(path, 0o600)
        return new_key, f"file:{path}"

    def _fernet(self) -> Fernet:
        key, _ = self._get_key_source()
        return Fernet(key)

    def key_source_label(self) -> str:
        _, source = self._get_key_source()
        if source == "env":
            return "VAULT_MASTER_KEY (env)"
        if source == "explicit":
            return "explicit"
        return "local_keyfile"

    def encrypt_dict(self, payload: dict[str, Any]) -> str:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        return self._fernet().encrypt(raw).decode("utf-8")

    def decrypt_dict(self, token: str) -> dict[str, Any]:
        try:
            raw = self._fernet().decrypt(token.encode("utf-8"))
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except InvalidToken as exc:
            raise ValueError("Vault anahtarı uyuşmuyor veya şifreli veri bozuk") from exc


def parse_service_account(raw_sa: Any) -> dict[str, Any]:
    if isinstance(raw_sa, dict):
        return raw_sa
    if isinstance(raw_sa, str) and raw_sa.strip():
        parsed = json.loads(raw_sa)
        if not isinstance(parsed, dict):
            raise ValueError("Service Account JSON bir nesne olmalıdır.")
        return parsed
    raise ValueError("Geçerli Service Account JSON verisi giriniz.")


def normalize_provider_payload(provider: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize provider-specific credential payloads."""
    if provider not in VALID_PROVIDERS:
        raise ValueError(f"Desteklenmeyen sağlayıcı: {provider}")

    clean = dict(payload or {})
    if provider == "google_service_account":
        sa = parse_service_account(clean.get("service_account_json"))
        if not sa.get("client_email") or not sa.get("private_key"):
            raise ValueError("Service Account JSON içinde client_email ve private_key zorunludur.")
        clean["service_account_json"] = sa
    elif provider == "cliproxy":
        base_url = (clean.get("base_url") or "http://127.0.0.1:8317/v1").strip().rstrip("/")
        clean["base_url"] = base_url
        clean["api_key"] = (clean.get("api_key") or "").strip()
        clean["default_model"] = (clean.get("default_model") or "").strip()
    elif provider == "google_custom_search":
        clean["api_key"] = (clean.get("api_key") or "").strip()
        clean["cx"] = (clean.get("cx") or "").strip()
        if not clean["api_key"] or not clean["cx"]:
            raise ValueError("Google Custom Search için api_key ve cx zorunludur.")
    elif provider == "google_oauth":
        clean["client_id"] = (clean.get("client_id") or "").strip()
        clean["client_secret"] = (clean.get("client_secret") or "").strip()
        if not clean["client_id"] or not clean["client_secret"]:
            raise ValueError("Google OAuth için client_id ve client_secret zorunludur.")
    elif provider == "google_ads":
        clean["developer_token"] = (clean.get("developer_token") or "").strip()
        clean["login_customer_id"] = (clean.get("login_customer_id") or "").strip()
        if not clean["developer_token"]:
            raise ValueError("Google Ads için developer_token zorunludur.")
    return clean


def build_safe_summary(
    provider: str,
    payload: dict[str, Any],
    metadata: dict[str, Any],
) -> dict[str, Any]:
    """Build a non-sensitive masked summary suitable for API responses."""
    summary: dict[str, Any] = {**metadata}

    if provider in ("google_oauth", "google_ads"):
        cid = payload.get("client_id", "")
        summary["client_id_masked"] = mask_secret(cid, 8, 12) if cid else ""
        summary["has_client_secret"] = bool(payload.get("client_secret"))
        summary["client_secret_masked"] = mask_secret(payload.get("client_secret"))
        summary["has_refresh_token"] = bool(payload.get("refresh_token"))
        summary["refresh_token_masked"] = mask_secret(payload.get("refresh_token"))
        if payload.get("scopes"):
            summary["scopes"] = payload["scopes"]

    if provider == "google_ads":
        summary["has_developer_token"] = bool(payload.get("developer_token"))
        summary["developer_token_masked"] = mask_secret(payload.get("developer_token"))
        summary["login_customer_id"] = payload.get("login_customer_id", "")
        if payload.get("oauth_vault_id"):
            summary["oauth_vault_id"] = int(payload["oauth_vault_id"])

    if provider == "google_service_account":
        sa = payload.get("service_account_json") or {}
        if isinstance(sa, str):
            try:
                sa = json.loads(sa)
            except Exception:
                sa = {}
        summary["client_email"] = sa.get("client_email", metadata.get("client_email", ""))
        summary["project_id"] = sa.get("project_id", metadata.get("project_id", ""))
        summary["has_private_key"] = bool(sa.get("private_key"))

    if provider == "cliproxy":
        summary["base_url"] = (payload.get("base_url") or "http://127.0.0.1:8317/v1").rstrip("/")
        summary["default_model"] = payload.get("default_model", "")
        summary["has_api_key"] = bool(payload.get("api_key"))
        summary["api_key_masked"] = mask_secret(payload.get("api_key"))

    if provider == "google_custom_search":
        summary["cx"] = payload.get("cx", "")
        summary["api_key_masked"] = mask_secret(payload.get("api_key"))

    return summary
