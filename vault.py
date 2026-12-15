"""
Şifreli Kimlik Bilgisi Kasası (Credential Vault)
Google Search Console, Google Analytics (GA4), Google Ads ve CLIProxyAPI (LLM)
kimlik bilgilerini Fernet (AES-128-CBC + HMAC-SHA256) ile şifreleyerek saklar.
"""

import base64
import hashlib
import json
import os
from datetime import datetime
from typing import Any, Dict, List, Optional

from cryptography.fernet import Fernet, InvalidToken

from . import db_storage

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


def mask_secret(value: Optional[str], visible_prefix: int = 4, visible_suffix: int = 4) -> str:
    """Hassas metinleri arayüz için güvenli biçimde maskeler."""
    if not value:
        return ""
    s = str(value).strip()
    if len(s) <= visible_prefix + visible_suffix + 2:
        return "••••"
    return f"{s[:visible_prefix]}••••{s[-visible_suffix:]}"


def _derive_fernet_key(raw_key: str) -> bytes:
    """Env değişkenindeki ham anahtardan geçerli 32-byte URL-safe base64 Fernet anahtarı üretir."""
    raw_bytes = raw_key.strip().encode("utf-8")
    try:
        Fernet(raw_bytes)
        return raw_bytes
    except Exception:
        digest = hashlib.sha256(raw_bytes).digest()
        return base64.urlsafe_b64encode(digest)


def _default_key_path() -> str:
    db_dir = os.path.dirname(os.path.abspath(db_storage.DB_PATH))
    return os.path.join(db_dir, ".vault.key")


class VaultCrypto:
    """Fernet tabanlı şifreleme/çözme yöneticisi."""

    def __init__(self, master_key: Optional[str] = None, key_path: Optional[str] = None):
        self._explicit_key = master_key
        self._key_path = key_path

    def _get_key_source(self) -> tuple[bytes, str]:
        if self._explicit_key:
            return _derive_fernet_key(self._explicit_key), "explicit"
        env_key = os.environ.get("VAULT_MASTER_KEY", "").strip()
        if env_key:
            return _derive_fernet_key(env_key), "env"

        path = self._key_path or _default_key_path()
        if os.path.exists(path):
            with open(path, "rb") as f:
                data = f.read().strip()
            return _derive_fernet_key(data.decode("utf-8")), f"file:{path}"

        os.makedirs(os.path.dirname(path), exist_ok=True)
        new_key = Fernet.generate_key()
        with open(path, "wb") as f:
            f.write(new_key)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        return new_key, f"file:{path}"

    def _fernet(self) -> Fernet:
        key, _ = self._get_key_source()
        return Fernet(key)

    def key_source_label(self) -> str:
        _, source = self._get_key_source()
        return "VAULT_MASTER_KEY (env)" if source == "env" else ("explicit" if source == "explicit" else "local_keyfile")

    def encrypt_dict(self, payload: Dict[str, Any]) -> str:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        return self._fernet().encrypt(raw).decode("utf-8")

    def decrypt_dict(self, token: str) -> Dict[str, Any]:
        try:
            raw = self._fernet().decrypt(token.encode("utf-8"))
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except InvalidToken as exc:
            raise ValueError("Vault anahtarı uyuşmuyor veya şifreli veri bozuk") from exc


def _parse_service_account(raw_sa: Any) -> Dict[str, Any]:
    if isinstance(raw_sa, dict):
        return raw_sa
    if isinstance(raw_sa, str) and raw_sa.strip():
        parsed = json.loads(raw_sa)
        if not isinstance(parsed, dict):
            raise ValueError("Service Account JSON bir nesne olmalıdır.")
        return parsed
    raise ValueError("Geçerli Service Account JSON verisi giriniz.")


def build_safe_summary(provider: str, payload: Dict[str, Any], metadata: Dict[str, Any]) -> Dict[str, Any]:
    """Dışarıya (API/UI) dönebilecek maskelenmiş ve güvenli özet bilgi üretir."""
    summary: Dict[str, Any] = {**metadata}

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
        summary["daily_limit"] = int(payload.get("daily_limit", 100) or 100)

    return summary


class VaultManager:
    """Vault CRUD ve güvenli çözümleme servisi."""

    def __init__(self, crypto: Optional[VaultCrypto] = None):
        self.crypto = crypto or VaultCrypto()

    def _row_to_safe_dict(self, row: Dict[str, Any]) -> Dict[str, Any]:
        provider = row["provider"]
        try:
            metadata = json.loads(row.get("metadata_json") or "{}")
        except Exception:
            metadata = {}

        decrypt_error = None
        try:
            payload = self.crypto.decrypt_dict(row["encrypted_payload"])
            summary = build_safe_summary(provider, payload, metadata)
        except Exception as exc:
            decrypt_error = str(exc)
            summary = {**metadata}

        return {
            "id": row["id"],
            "name": row["name"],
            "provider": provider,
            "status": "error" if decrypt_error else row.get("status", "active"),
            "last_verified_at": row.get("last_verified_at"),
            "last_error": decrypt_error or row.get("last_error"),
            "created_at": row.get("created_at"),
            "updated_at": row.get("updated_at"),
            "summary": summary,
        }

    def list_secrets(self, provider: Optional[str] = None) -> List[Dict[str, Any]]:
        rows = db_storage.sqlite_storage.list_vault_secrets_raw(provider=provider)
        return [self._row_to_safe_dict(r) for r in rows]

    def get_secret_safe(self, secret_id: int) -> Optional[Dict[str, Any]]:
        row = db_storage.sqlite_storage.get_vault_secret_raw(secret_id)
        return self._row_to_safe_dict(row) if row else None

    def get_secret_decrypted(self, secret_id: int) -> Optional[Dict[str, Any]]:
        row = db_storage.sqlite_storage.get_vault_secret_raw(secret_id)
        if not row:
            return None
        payload = self.crypto.decrypt_dict(row["encrypted_payload"])
        try:
            metadata = json.loads(row.get("metadata_json") or "{}")
        except Exception:
            metadata = {}
        return {
            "id": row["id"],
            "name": row["name"],
            "provider": row["provider"],
            "status": row.get("status", "active"),
            "payload": payload,
            "metadata": metadata,
            "last_verified_at": row.get("last_verified_at"),
            "last_error": row.get("last_error"),
        }

    def _normalize_payload(self, provider: str, payload: Dict[str, Any]) -> tuple[Dict[str, Any], Dict[str, Any], str]:
        p = dict(payload or {})
        metadata: Dict[str, Any] = {}
        status = "active"

        if provider not in VALID_PROVIDERS:
            raise ValueError(f"Desteklenmeyen Vault sağlayıcısı: {provider}")

        if provider == "google_service_account":
            sa_dict = _parse_service_account(p.get("service_account_json"))
            if not sa_dict.get("client_email") or not sa_dict.get("private_key"):
                raise ValueError("Service Account JSON içinde 'client_email' ve 'private_key' zorunludur.")
            p["service_account_json"] = sa_dict
            metadata["client_email"] = sa_dict["client_email"]
            metadata["project_id"] = sa_dict.get("project_id", "")

        elif provider == "google_oauth":
            p["client_id"] = (p.get("client_id") or "").strip()
            p["client_secret"] = (p.get("client_secret") or "").strip()
            p["refresh_token"] = (p.get("refresh_token") or "").strip()
            if not p["client_id"] or not p["client_secret"]:
                raise ValueError("Google OAuth için Client ID ve Client Secret zorunludur.")
            if not p["refresh_token"]:
                status = "needs_auth"

        elif provider == "google_ads":
            p["developer_token"] = (p.get("developer_token") or "").strip()
            p["login_customer_id"] = (p.get("login_customer_id") or "").replace("-", "").strip()
            if not p["developer_token"]:
                raise ValueError("Google Ads için Developer Token zorunludur.")
            if p.get("oauth_vault_id"):
                p["oauth_vault_id"] = int(p["oauth_vault_id"])
            else:
                p["client_id"] = (p.get("client_id") or "").strip()
                p["client_secret"] = (p.get("client_secret") or "").strip()
                p["refresh_token"] = (p.get("refresh_token") or "").strip()
                if not p["refresh_token"]:
                    status = "needs_auth"

        elif provider == "cliproxy":
            base_url = (p.get("base_url") or "http://127.0.0.1:8317/v1").strip().rstrip("/")
            if not base_url.startswith(("http://", "https://")):
                raise ValueError("CLIProxyAPI Base URL http:// veya https:// ile başlamalıdır.")
            p["base_url"] = base_url
            p["api_key"] = (p.get("api_key") or "").strip()
            p["default_model"] = (p.get("default_model") or "").strip()
            metadata["base_url"] = base_url

        elif provider == "google_custom_search":
            p["api_key"] = (p.get("api_key") or "").strip()
            p["cx"] = (p.get("cx") or "").strip()
            if not p["api_key"] or not p["cx"]:
                raise ValueError("API Key ve CX ID zorunludur.")

        return p, metadata, status

    def create_secret(
        self,
        name: str,
        provider: str,
        payload: Dict[str, Any],
        metadata: Optional[Dict[str, Any]] = None,
        status: Optional[str] = None,
    ) -> Dict[str, Any]:
        if not name or not name.strip():
            raise ValueError("Kasa kaydı için ad zorunludur.")
        clean_provider = provider.strip().lower()
        norm_payload, norm_meta, default_status = self._normalize_payload(clean_provider, payload)
        merged_meta = {**norm_meta, **(metadata or {})}
        encrypted = self.crypto.encrypt_dict(norm_payload)
        new_id = db_storage.sqlite_storage.insert_vault_secret(
            name=name.strip(),
            provider=clean_provider,
            encrypted_payload=encrypted,
            metadata_json=json.dumps(merged_meta, ensure_ascii=False),
            status=status or default_status,
        )
        return self.get_secret_safe(new_id)  # type: ignore[return-value]

    def update_secret(
        self,
        secret_id: int,
        name: Optional[str] = None,
        payload: Optional[Dict[str, Any]] = None,
        metadata: Optional[Dict[str, Any]] = None,
        status: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        existing = self.get_secret_decrypted(secret_id)
        if not existing:
            return None

        provider = existing["provider"]
        merged_payload = dict(existing["payload"])
        if payload is not None:
            for k, v in payload.items():
                if k in SENSITIVE_KEYS:
                    if v is None or (isinstance(v, str) and (not v.strip() or "••••" in v)):
                        continue
                merged_payload[k] = v

        norm_payload, norm_meta, default_status = self._normalize_payload(provider, merged_payload)
        merged_meta = {**existing["metadata"], **norm_meta, **(metadata or {})}
        encrypted = self.crypto.encrypt_dict(norm_payload)

        db_storage.sqlite_storage.update_vault_secret_row(
            secret_id=secret_id,
            name=name if name is not None else existing["name"],
            encrypted_payload=encrypted,
            metadata_json=json.dumps(merged_meta, ensure_ascii=False),
            status=status or default_status,
        )
        return self.get_secret_safe(secret_id)

    def delete_secret(self, secret_id: int) -> bool:
        return db_storage.sqlite_storage.delete_vault_secret_row(secret_id)

    def mark_verified(self, secret_id: int, ok: bool, error: Optional[str] = None) -> None:
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if ok:
            db_storage.sqlite_storage.update_vault_secret_row(
                secret_id=secret_id,
                status="active",
                last_verified_at=now_str,
                clear_error=True,
            )
        else:
            db_storage.sqlite_storage.update_vault_secret_row(
                secret_id=secret_id,
                status="error",
                last_verified_at=now_str,
                last_error=(error or "Doğrulama başarısız")[:500],
            )

    def get_vault_status(self) -> Dict[str, Any]:
        secrets = self.list_secrets()
        by_provider: Dict[str, int] = {}
        for s in secrets:
            by_provider[s["provider"]] = by_provider.get(s["provider"], 0) + 1
        return {
            "ready": True,
            "key_source": self.crypto.key_source_label(),
            "total_secrets": len(secrets),
            "by_provider": by_provider,
        }


vault_manager = VaultManager()
