"""Full database + Vault key .zip backup export and safe live restore service."""

from __future__ import annotations

import asyncio
import contextlib
import io
import json
import os
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from ... import __version__
from ...core.config import Settings, get_settings
from ...core.database import DatabaseManager
from ...core.exceptions import AppError, ConflictError, ValidationError
from ...core.security import VaultCrypto
from ..agent_api import settings_service as agent_settings_service
from ..agent_api.security import AgentRuntimeConfig, SlidingWindowLimiter

MAX_BACKUP_BYTES = 250 * 1024 * 1024  # 250 MB
SQLITE_MAGIC = b"SQLite format 3\x00"


def resolve_sqlite_file(db: DatabaseManager) -> Path:
    url = db.database_url
    prefix = "sqlite+aiosqlite:///"
    if not url.startswith(prefix):
        raise ValidationError("Yedekleme yalnızca SQLite veritabanı için desteklenir.")
    raw_path = unquote(url[len(prefix) :])
    if raw_path == ":memory:":
        raise ValidationError("Bellek-içi (:memory:) veritabanı dışa aktarılamaz.")
    return Path(raw_path).resolve()


def _sqlite_backup_sync(src_path: Path, dst_path: Path) -> None:
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(str(src_path), timeout=30.0)
    dst = sqlite3.connect(str(dst_path), timeout=30.0)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def _collect_counts_sync(db_path: Path) -> dict[str, int]:
    conn = sqlite3.connect(str(db_path), timeout=15.0)
    try:
        cur = conn.cursor()
        tables = {
            row[0]
            for row in cur.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        counts: dict[str, int] = {}
        for tbl in ("projects", "keywords", "rankings", "vault_secrets", "google_api_keys"):
            if tbl in tables:
                counts[tbl] = int(cur.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0])
            else:
                counts[tbl] = 0
        return counts
    finally:
        conn.close()


def _validate_sqlite_sync(db_path: Path) -> dict[str, int]:
    if not db_path.is_file() or db_path.stat().st_size < 100:
        raise ValidationError("Geçersiz veya boş SQLite veritabanı dosyası.")
    with db_path.open("rb") as fh:
        if fh.read(16) != SQLITE_MAGIC:
            raise ValidationError("Dosya geçerli bir SQLite 3 veritabanı değil.")
    conn = sqlite3.connect(str(db_path), timeout=15.0)
    try:
        cur = conn.cursor()
        check = cur.execute("PRAGMA integrity_check").fetchone()
        if not check or str(check[0]).lower() != "ok":
            raise ValidationError(f"Veritabanı bütünlük kontrolü başarısız: {check}")
        tables = {
            row[0]
            for row in cur.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        if "projects" not in tables:
            raise ValidationError("Bu SQLite dosyası bir Crawl4AI Tracker yedeği değil ('projects' tablosu yok).")
    finally:
        conn.close()
    return _collect_counts_sync(db_path)


def _read_active_vault_key_text(db_path: Path) -> str:
    env_key = os.environ.get("VAULT_MASTER_KEY", "").strip()
    if env_key:
        return env_key
    key_file = db_path.parent / ".vault.key"
    if key_file.is_file():
        return key_file.read_text(encoding="utf-8").strip()
    return ""


def _reencrypt_db_secrets_sync(
    db_path: Path, *, source_key: str, target_key: str
) -> int:
    """Re-encrypt vault_secrets and agent_gateway_config rows from source_key to target_key."""
    src_crypto = VaultCrypto(master_key=source_key)
    dst_crypto = VaultCrypto(master_key=target_key)
    reencrypted = 0

    conn = sqlite3.connect(str(db_path), timeout=20.0)
    try:
        cur = conn.cursor()
        tables = {
            row[0]
            for row in cur.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }

        if "vault_secrets" in tables:
            rows = cur.execute("SELECT id, encrypted_payload FROM vault_secrets").fetchall()
            for row_id, enc in rows:
                if not enc:
                    continue
                try:
                    dst_crypto.decrypt_dict(enc)
                    continue
                except Exception:
                    pass
                try:
                    plain = src_crypto.decrypt_dict(enc)
                    cur.execute(
                        "UPDATE vault_secrets SET encrypted_payload = ? WHERE id = ?",
                        (dst_crypto.encrypt_dict(plain), row_id),
                    )
                    reencrypted += 1
                except Exception:
                    pass

        if "agent_gateway_config" in tables:
            rows = cur.execute(
                "SELECT id, write_key_encrypted, readonly_key_encrypted FROM agent_gateway_config"
            ).fetchall()
            for row_id, w_enc, r_enc in rows:
                new_w, new_r = w_enc, r_enc
                changed = False
                for attr, val in (("w", w_enc), ("r", r_enc)):
                    if not val:
                        continue
                    try:
                        dst_crypto.decrypt_dict(val)
                        continue
                    except Exception:
                        pass
                    try:
                        plain = src_crypto.decrypt_dict(val)
                        re_val = dst_crypto.encrypt_dict(plain)
                        if attr == "w":
                            new_w = re_val
                        else:
                            new_r = re_val
                        changed = True
                        reencrypted += 1
                    except Exception:
                        pass
                if changed:
                    cur.execute(
                        "UPDATE agent_gateway_config SET write_key_encrypted = ?, readonly_key_encrypted = ? WHERE id = ?",
                        (new_w, new_r, row_id),
                    )

        conn.commit()
    finally:
        conn.close()
    return reencrypted


def _build_backup_zip_sync(db_path: Path, *, include_vault_key: bool) -> tuple[bytes, str]:
    if not db_path.is_file():
        raise AppError("Veritabanı dosyası bulunamadı.", status_code=404)

    ts = datetime.now(UTC).strftime("%Y%m%d-%H%M")
    filename = f"crawl4ai-tracker-backup-{ts}.zip"

    with tempfile.TemporaryDirectory(prefix="c4t-export-") as tmpdir:
        clean_db = Path(tmpdir) / "seo_tracker.db"
        _sqlite_backup_sync(db_path, clean_db)
        counts = _collect_counts_sync(clean_db)
        vault_key_text = _read_active_vault_key_text(db_path) if include_vault_key else ""

        manifest = {
            "app": "Crawl4AI Tracker",
            "version": __version__,
            "created_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "includes_vault_key": bool(vault_key_text),
            "counts": counts,
        }

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(clean_db, arcname="seo_tracker.db")
            zf.writestr("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False))
            if vault_key_text:
                zf.writestr(".vault.key", vault_key_text + "\n")
        return buf.getvalue(), filename


async def export_backup_zip(
    db: DatabaseManager, *, include_vault_key: bool = True
) -> tuple[bytes, str]:
    db_path = resolve_sqlite_file(db)
    return await asyncio.to_thread(
        _build_backup_zip_sync, db_path, include_vault_key=include_vault_key
    )


async def import_backup_zip(
    db: DatabaseManager,
    zip_bytes: bytes,
    *,
    scanner_busy: bool = False,
    settings: Settings | None = None,
    runtime: AgentRuntimeConfig | None = None,
    limiter: SlidingWindowLimiter | None = None,
) -> dict[str, Any]:
    if scanner_busy:
        raise ConflictError(
            "Aktif bir tarama çalışırken yedek geri yüklenemez. Önce taramayı durdurun."
        )
    if not zip_bytes:
        raise ValidationError("Yüklenen yedek dosyası boş.")
    if len(zip_bytes) > MAX_BACKUP_BYTES:
        raise ValidationError("Yedek dosyası 250 MB sınırını aşıyor.")

    target_db_path = resolve_sqlite_file(db)
    cfg = settings or get_settings()

    with tempfile.TemporaryDirectory(prefix="c4t-import-") as tmpdir:
        tmp_root = Path(tmpdir)
        staged_db = tmp_root / "seo_tracker.db"
        backup_vault_key = ""

        try:
            with zipfile.ZipFile(io.BytesIO(zip_bytes), mode="r") as zf:
                names = set(zf.namelist())
                if "seo_tracker.db" not in names:
                    raise ValidationError("Yedek paketi içinde 'seo_tracker.db' bulunamadı.")
                staged_db.write_bytes(zf.read("seo_tracker.db"))
                if ".vault.key" in names:
                    backup_vault_key = zf.read(".vault.key").decode("utf-8", errors="ignore").strip()
        except zipfile.BadZipFile as exc:
            raise ValidationError("Geçersiz .zip yedek dosyası.") from exc

        restored_counts = await asyncio.to_thread(_validate_sqlite_sync, staged_db)

        env_master = os.environ.get("VAULT_MASTER_KEY", "").strip()
        reencrypted = 0
        vault_key_restored = False
        if backup_vault_key and env_master:
            reencrypted = await asyncio.to_thread(
                _reencrypt_db_secrets_sync,
                staged_db,
                source_key=backup_vault_key,
                target_key=env_master,
            )
            vault_key_restored = True

        # Pre-restore safety snapshot of current DB
        pre_restore_path = target_db_path.with_name(f"{target_db_path.name}.pre_restore.bak")
        if target_db_path.is_file():
            with contextlib.suppress(Exception):
                await asyncio.to_thread(_sqlite_backup_sync, target_db_path, pre_restore_path)

        # Dispose pool so WAL handles are fully released on Windows & Linux
        await db.dispose()

        for suffix in ("-wal", "-shm"):
            sidecar = Path(f"{target_db_path}{suffix}")
            if sidecar.is_file():
                with contextlib.suppress(OSError):
                    sidecar.unlink()

        target_db_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(staged_db, target_db_path)

        if backup_vault_key and not env_master:
            key_file = target_db_path.parent / ".vault.key"
            key_file.write_text(backup_vault_key + "\n", encoding="utf-8")
            with contextlib.suppress(OSError):
                os.chmod(key_file, 0o600)
            vault_key_restored = True

    await db.init_schema()
    if runtime is not None:
        async with db.session_factory() as session:
            await agent_settings_service.sync_runtime_from_db(
                session, cfg=cfg, runtime=runtime, limiter=limiter
            )

    return {
        "success": True,
        "counts": restored_counts,
        "vault_key_restored": vault_key_restored,
        "reencrypted_secrets": reencrypted,
        "pre_restore_backup": pre_restore_path.name if pre_restore_path.is_file() else None,
        "message": (
            f"Yedek başarıyla geri yüklendi ({restored_counts.get('projects', 0)} proje, "
            f"{restored_counts.get('rankings', 0)} sıralama kaydı, "
            f"{restored_counts.get('vault_secrets', 0)} Vault kaydı)."
        ),
    }
