"""Persistent settings & key rotation service for the MCP & Agent API dashboard page."""

from __future__ import annotations

import json
import secrets
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.config import Settings, get_settings
from ...core.models import AgentGatewayConfig, ExternalQueryCache
from ...core.security import VaultCrypto, mask_secret
from ..vault import service as vault_service
from .security import AgentRuntimeConfig, SlidingWindowLimiter

_crypto = VaultCrypto()

MCP_TOOL_CATALOG: list[dict[str, str]] = [
    {"name": "manage_projects", "scope": "read/write", "summary": "Markaları + bağlı GSC/GA4/Ads durumlarını listele, proje ekle/sil"},
    {"name": "get_brand_overview", "scope": "read", "summary": "Marka KPI özeti, trend, yükselen/düşenler ve genel görünürlük"},
    {"name": "get_brand_rankings", "scope": "read", "summary": "Güncel sıralamalar + çoklu motor matrisi + Ads hacim/CPC"},
    {"name": "get_rank_changes", "scope": "read", "summary": "Günlük / haftalık / aylık yükselen ve düşen anahtar kelimeler"},
    {"name": "get_keyword_history", "scope": "read", "summary": "Tek kelimenin geçmiş sıralama grafiği, SERP özellikleri ve rakipleri"},
    {"name": "serp_lookup", "scope": "read", "summary": "Anlık Google SERP (Top 10/30, People Also Ask, ilgili aramalar, sıra)"},
    {"name": "get_keyword_metrics", "scope": "read", "summary": "Google Ads aylık arama hacmi, rekabet, CPC ve kelime fikirleri"},
    {"name": "get_content_brief_data", "scope": "read", "summary": "SEO içerik üreticisine tek çağrıda SERP + marka sırası + GSC + Ads brifi"},
    {"name": "query_gsc", "scope": "read", "summary": "Kurulu GSC üzerinden esnek tıklama/gösterim/CTR/pozisyon raporu"},
    {"name": "query_ga4", "scope": "read", "summary": "Kurulu GA4 üzerinden organik landing page, kanal ve site içi arama raporu"},
    {"name": "query_google_ads", "scope": "read", "summary": "Kurulu Google Ads üzerinden arama terimleri, kampanyalar ve fikirler"},
    {"name": "manage_keywords", "scope": "read/write", "summary": "Kelime havuzu, çok kaynaklı keşif (GSC/GA4/Ads/LLM) ve alaka puanlama"},
    {"name": "manage_scanner", "scope": "read/write", "summary": "Canlı tarama durumu, geçmiş koşular, tarama başlat/durdur"},
    {"name": "manage_scheduler", "scope": "read/write", "summary": "Saat dilimli otomatik tarama zamanlayıcılarını oku/güncelle"},
    {"name": "manage_indexnow", "scope": "read/write", "summary": "IndexNow anahtar doğrulama, sitemap ayrıştırma ve URL gönderimi"},
    {"name": "manage_backlinks_and_system", "scope": "read/write", "summary": "Sistem sağlığı, Serper kota durumu ve Backlink Pilot yönetimi"},
]


class AgentSettingsUpdateRequest(BaseModel):
    enabled: bool = True
    rate_limit_rpm: int = Field(default=60, ge=5, le=1000)
    expensive_rpm: int = Field(default=15, ge=1, le=300)
    serp_cache_ttl: int = Field(default=14400, ge=0, le=604800)
    analytics_cache_ttl: int = Field(default=1800, ge=0, le=86400)


class AgentKeyRotateRequest(BaseModel):
    scope: Literal["write", "read"] = "write"


def _now_str() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")


def _decrypt_key(raw_enc: str) -> str:
    if not raw_enc:
        return ""
    try:
        data = _crypto.decrypt_dict(raw_enc)
        return str(data.get("key") or "").strip()
    except Exception:
        return ""


def _encrypt_key(plain: str) -> str:
    return _crypto.encrypt_dict({"key": plain}) if plain else ""


async def _get_or_create_row(session: AsyncSession, cfg: Settings) -> AgentGatewayConfig:
    row = await session.get(AgentGatewayConfig, 1)
    if row is None:
        row = AgentGatewayConfig(
            id=1,
            enabled=True,
            write_key_encrypted="",
            readonly_key_encrypted="",
            rate_limit_rpm=cfg.agent_rate_limit_rpm,
            expensive_rpm=cfg.agent_expensive_rpm,
            serp_cache_ttl=cfg.agent_serp_cache_ttl,
            analytics_cache_ttl=cfg.agent_analytics_cache_ttl,
            updated_at=_now_str(),
        )
        session.add(row)
        await session.commit()
        await session.refresh(row)
    return row


def _apply_row_to_runtime(
    row: AgentGatewayConfig,
    runtime: AgentRuntimeConfig,
    limiter: SlidingWindowLimiter | None = None,
) -> None:
    runtime.enabled = bool(row.enabled)
    runtime.db_write_key = _decrypt_key(row.write_key_encrypted)
    runtime.db_readonly_key = _decrypt_key(row.readonly_key_encrypted)
    runtime.rate_limit_rpm = int(row.rate_limit_rpm)
    runtime.expensive_rpm = int(row.expensive_rpm)
    runtime.serp_cache_ttl = int(row.serp_cache_ttl)
    runtime.analytics_cache_ttl = int(row.analytics_cache_ttl)
    if limiter is not None:
        limiter.update_limits(
            general_rpm=runtime.rate_limit_rpm,
            expensive_rpm=runtime.expensive_rpm,
        )


async def sync_runtime_from_db(
    session: AsyncSession,
    *,
    cfg: Settings,
    runtime: AgentRuntimeConfig,
    limiter: SlidingWindowLimiter | None = None,
) -> AgentGatewayConfig:
    row = await _get_or_create_row(session, cfg)
    _apply_row_to_runtime(row, runtime, limiter)
    return row


async def get_settings_view(
    session: AsyncSession,
    *,
    base_url: str,
    cfg: Settings | None = None,
    runtime: AgentRuntimeConfig | None = None,
) -> dict[str, Any]:
    settings = cfg or get_settings()
    row = await _get_or_create_row(session, settings)
    if runtime is not None:
        _apply_row_to_runtime(row, runtime)

    db_write = _decrypt_key(row.write_key_encrypted)
    db_read = _decrypt_key(row.readonly_key_encrypted)
    env_write = bool(settings.agent_api_key.strip())
    env_read = bool(settings.agent_readonly_key.strip())

    cache_count = int(
        (await session.execute(select(func.count(ExternalQueryCache.cache_key)))).scalar() or 0
    )
    pool = await vault_service.list_google_api_pool(session)

    mcp_url = f"{base_url.rstrip('/')}/mcp"
    rest_base = f"{base_url.rstrip('/')}/api/v1/agent"
    placeholder_key = "YOUR_API_KEY"

    mcp_http_config = json.dumps(
        {
            "mcpServers": {
                "crawl4ai-tracker": {
                    "url": mcp_url,
                    "headers": {"Authorization": f"Bearer {placeholder_key}"},
                }
            }
        },
        indent=2,
        ensure_ascii=False,
    )
    mcp_stdio_config = json.dumps(
        {
            "mcpServers": {
                "crawl4ai-tracker": {
                    "command": "crawl4ai-tracker",
                    "args": ["mcp"],
                }
            }
        },
        indent=2,
        ensure_ascii=False,
    )
    curl_example = (
        f'curl -X POST "{rest_base}/content-brief" \\\n'
        f'  -H "Authorization: Bearer {placeholder_key}" \\\n'
        f'  -H "Content-Type: application/json" \\\n'
        f'  -d \'{{"domain": "markaniz.com", "keyword": "hedef kelime", "location": "tr", "language": "tr"}}\''
    )

    return {
        "enabled": bool(row.enabled),
        "mcp_url": mcp_url,
        "rest_base_url": rest_base,
        "guide_url": f"{rest_base}/guide",
        "has_write_key": bool(db_write or env_write),
        "db_write_key_set": bool(db_write),
        "env_write_key_set": env_write,
        "write_key_masked": mask_secret(db_write) if db_write else ("(.env)" if env_write else ""),
        "has_readonly_key": bool(db_read or env_read),
        "db_readonly_key_set": bool(db_read),
        "env_readonly_key_set": env_read,
        "readonly_key_masked": mask_secret(db_read) if db_read else ("(.env)" if env_read else ""),
        "localhost_open_mode": not (db_write or env_write or db_read or env_read),
        "rate_limit_rpm": int(row.rate_limit_rpm),
        "expensive_rpm": int(row.expensive_rpm),
        "serp_cache_ttl": int(row.serp_cache_ttl),
        "analytics_cache_ttl": int(row.analytics_cache_ttl),
        "cache_entries": cache_count,
        "serper_pool_remaining": pool.total_remaining,
        "tools_count": len(MCP_TOOL_CATALOG),
        "tools": MCP_TOOL_CATALOG,
        "mcp_http_config": mcp_http_config,
        "mcp_stdio_config": mcp_stdio_config,
        "curl_example": curl_example,
        "updated_at": row.updated_at,
    }


async def update_settings(
    session: AsyncSession,
    body: AgentSettingsUpdateRequest,
    *,
    cfg: Settings,
    runtime: AgentRuntimeConfig,
    limiter: SlidingWindowLimiter,
) -> AgentGatewayConfig:
    row = await _get_or_create_row(session, cfg)
    row.enabled = bool(body.enabled)
    row.rate_limit_rpm = int(body.rate_limit_rpm)
    row.expensive_rpm = int(body.expensive_rpm)
    row.serp_cache_ttl = int(body.serp_cache_ttl)
    row.analytics_cache_ttl = int(body.analytics_cache_ttl)
    row.updated_at = _now_str()
    await session.commit()
    await session.refresh(row)
    _apply_row_to_runtime(row, runtime, limiter)
    return row


async def rotate_api_key(
    session: AsyncSession,
    scope: Literal["write", "read"],
    *,
    cfg: Settings,
    runtime: AgentRuntimeConfig,
) -> str:
    row = await _get_or_create_row(session, cfg)
    prefix = "c4t_rw_" if scope == "write" else "c4t_ro_"
    plain = prefix + secrets.token_urlsafe(28)
    enc = _encrypt_key(plain)
    if scope == "write":
        row.write_key_encrypted = enc
    else:
        row.readonly_key_encrypted = enc
    row.updated_at = _now_str()
    await session.commit()
    await session.refresh(row)
    _apply_row_to_runtime(row, runtime)
    return plain


async def revoke_api_key(
    session: AsyncSession,
    scope: Literal["write", "read"],
    *,
    cfg: Settings,
    runtime: AgentRuntimeConfig,
) -> None:
    row = await _get_or_create_row(session, cfg)
    if scope == "write":
        row.write_key_encrypted = ""
    else:
        row.readonly_key_encrypted = ""
    row.updated_at = _now_str()
    await session.commit()
    await session.refresh(row)
    _apply_row_to_runtime(row, runtime)


async def clear_query_cache(session: AsyncSession) -> int:
    res = await session.execute(delete(ExternalQueryCache))
    await session.commit()
    return int(getattr(res, "rowcount", 0) or 0)
