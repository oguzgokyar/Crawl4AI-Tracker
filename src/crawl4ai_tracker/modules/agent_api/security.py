"""Basic API-key security, runtime config sync, read/write scopes, and rate limiting."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from collections import defaultdict, deque
from collections.abc import Mapping
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Literal

from fastapi import Depends, HTTPException, Request

from ...core.config import Settings, get_settings

AgentScope = Literal["read", "write"]
LOCAL_HOSTS = frozenset({"127.0.0.1", "::1", "localhost", "testclient"})

CURRENT_AGENT_SCOPE: ContextVar[AgentScope] = ContextVar("current_agent_scope", default="write")


@dataclass(frozen=True)
class AgentAuthContext:
    scope: AgentScope
    client_id: str
    auth_mode: str


@dataclass
class AgentRuntimeConfig:
    """In-memory mirror of DB + env agent settings for zero-overhead auth & cache checks."""

    enabled: bool = True
    db_write_key: str = ""
    db_readonly_key: str = ""
    rate_limit_rpm: int = 60
    expensive_rpm: int = 15
    serp_cache_ttl: int = 14400
    analytics_cache_ttl: int = 1800

    @classmethod
    def from_settings(cls, cfg: Settings) -> AgentRuntimeConfig:
        return cls(
            enabled=True,
            rate_limit_rpm=cfg.agent_rate_limit_rpm,
            expensive_rpm=cfg.agent_expensive_rpm,
            serp_cache_ttl=cfg.agent_serp_cache_ttl,
            analytics_cache_ttl=cfg.agent_analytics_cache_ttl,
        )


class SlidingWindowLimiter:
    """Lightweight in-memory per-client sliding-window rate limiter (60s window)."""

    def __init__(self, *, general_rpm: int = 60, expensive_rpm: int = 15) -> None:
        self.general_rpm = max(1, int(general_rpm))
        self.expensive_rpm = max(1, int(expensive_rpm))
        self._buckets: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    def update_limits(self, *, general_rpm: int, expensive_rpm: int) -> None:
        self.general_rpm = max(1, int(general_rpm))
        self.expensive_rpm = max(1, int(expensive_rpm))

    def check(self, client_id: str, *, bucket: Literal["general", "expensive"] = "general") -> tuple[bool, int]:
        limit = self.expensive_rpm if bucket == "expensive" else self.general_rpm
        now = time.monotonic()
        cutoff = now - 60.0
        key = (bucket, client_id)
        q = self._buckets[key]
        while q and q[0] <= cutoff:
            q.popleft()
        if len(q) >= limit:
            retry_after = max(1, int(60.0 - (now - q[0])) + 1)
            return False, retry_after
        q.append(now)
        return True, 0

    def reset(self) -> None:
        self._buckets.clear()


def _parse_keys(raw: str) -> list[str]:
    return [part.strip() for part in (raw or "").split(",") if part.strip()]


def _extract_token(headers: Mapping[str, str]) -> str:
    lower = {k.lower(): v for k, v in headers.items()}
    auth = (lower.get("authorization") or "").strip()
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return (lower.get("x-api-key") or "").strip()


def _token_fingerprint(token: str) -> str:
    return "key:" + hashlib.sha256(token.encode("utf-8")).hexdigest()[:12]


def _effective_client_ip(headers: Mapping[str, str], client_host: str | None) -> str:
    lower = {k.lower(): v for k, v in headers.items()}
    xff = (lower.get("x-forwarded-for") or "").strip()
    if xff:
        first = xff.split(",")[0].strip()
        if first:
            return first
    xri = (lower.get("x-real-ip") or "").strip()
    if xri:
        return xri
    return (client_host or "").strip()


def resolve_agent_auth(
    headers: Mapping[str, str],
    client_host: str | None,
    settings: Settings | None = None,
    runtime: AgentRuntimeConfig | None = None,
) -> AgentAuthContext:
    """Validate enabled flag + Bearer/X-API-Key token or fail-closed to localhost."""
    if runtime is not None and not runtime.enabled:
        raise HTTPException(
            status_code=503,
            detail="MCP & Agent API şu anda kapalı. Ayarlar > MCP & Agent API ekranından etkinleştirin.",
        )

    cfg = settings or get_settings()
    write_keys = _parse_keys(cfg.agent_api_key)
    read_keys = _parse_keys(cfg.agent_readonly_key)
    if runtime is not None:
        if runtime.db_write_key.strip():
            write_keys.append(runtime.db_write_key.strip())
        if runtime.db_readonly_key.strip():
            read_keys.append(runtime.db_readonly_key.strip())

    token = _extract_token(headers)

    if write_keys or read_keys:
        if not token:
            raise HTTPException(
                status_code=401,
                detail="API anahtarı zorunludur (Authorization: Bearer <key> veya X-API-Key).",
                headers={"WWW-Authenticate": "Bearer"},
            )
        for candidate in write_keys:
            if hmac.compare_digest(token, candidate):
                return AgentAuthContext(
                    scope="write",
                    client_id=_token_fingerprint(token),
                    auth_mode="api_key",
                )
        for candidate in read_keys:
            if hmac.compare_digest(token, candidate):
                return AgentAuthContext(
                    scope="read",
                    client_id=_token_fingerprint(token),
                    auth_mode="readonly_key",
                )
        raise HTTPException(
            status_code=401,
            detail="Geçersiz API anahtarı.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    effective_ip = _effective_client_ip(headers, client_host)
    if effective_ip in LOCAL_HOSTS:
        return AgentAuthContext(scope="write", client_id=f"local:{effective_ip}", auth_mode="localhost")

    raise HTTPException(
        status_code=403,
        detail=(
            "Dış ağdan erişim kapalı. VPS/alan adı üzerinden bağlanmak için "
            "Ayarlar > MCP & Agent API ekranından anahtar üretin veya SEO_AGENT_API_KEY tanımlayın."
        ),
    )


def get_agent_limiter(request: Request) -> SlidingWindowLimiter:
    limiter: SlidingWindowLimiter | None = getattr(request.app.state, "agent_limiter", None)
    if limiter is None:
        cfg = getattr(request.app.state, "settings", None) or get_settings()
        limiter = SlidingWindowLimiter(
            general_rpm=cfg.agent_rate_limit_rpm,
            expensive_rpm=cfg.agent_expensive_rpm,
        )
        request.app.state.agent_limiter = limiter
    return limiter


def get_agent_runtime(request: Request) -> AgentRuntimeConfig:
    rt: AgentRuntimeConfig | None = getattr(request.app.state, "agent_runtime", None)
    if rt is None:
        cfg = getattr(request.app.state, "settings", None) or get_settings()
        rt = AgentRuntimeConfig.from_settings(cfg)
        request.app.state.agent_runtime = rt
    return rt


def _enforce_rate_limit(
    request: Request,
    ctx: AgentAuthContext,
    bucket: Literal["general", "expensive"],
) -> None:
    limiter = get_agent_limiter(request)
    allowed, retry_after = limiter.check(ctx.client_id, bucket=bucket)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=f"Hız sınırı aşıldı ({bucket}). {retry_after} saniye sonra tekrar deneyin.",
            headers={"Retry-After": str(retry_after)},
        )


def require_agent_read(request: Request) -> AgentAuthContext:
    cfg: Settings = getattr(request.app.state, "settings", None) or get_settings()
    rt = get_agent_runtime(request)
    client_host = request.client.host if request.client else None
    ctx = resolve_agent_auth(request.headers, client_host, cfg, rt)
    _enforce_rate_limit(request, ctx, "general")
    return ctx


def require_agent_expensive(
    request: Request, ctx: AgentAuthContext = Depends(require_agent_read)
) -> AgentAuthContext:
    _enforce_rate_limit(request, ctx, "expensive")
    return ctx


def require_agent_write(
    request: Request, ctx: AgentAuthContext = Depends(require_agent_read)
) -> AgentAuthContext:
    if ctx.scope != "write":
        raise HTTPException(
            status_code=403,
            detail="Bu işlem yazma yetkisi gerektirir (tam yetkili API anahtarı kullanın).",
        )
    return ctx


def assert_mcp_write_scope() -> None:
    if CURRENT_AGENT_SCOPE.get() != "write":
        raise PermissionError(
            "Bu MCP aracı yazma yetkisi gerektirir. Salt-okunur anahtar ile çağrılamaz."
        )


class McpAuthMiddleware:
    """ASGI wrapper protecting mounted Streamable HTTP /mcp with the same auth & rate limiter."""

    def __init__(
        self,
        app: Any,
        *,
        settings_getter: Any,
        limiter_getter: Any,
        runtime_getter: Any = None,
    ) -> None:
        self.app = app
        self._settings_getter = settings_getter
        self._limiter_getter = limiter_getter
        self._runtime_getter = runtime_getter

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        raw_headers = scope.get("headers") or []
        headers = {k.decode("latin-1"): v.decode("latin-1") for k, v in raw_headers}
        client = scope.get("client")
        client_host = client[0] if client else None
        runtime = self._runtime_getter() if self._runtime_getter else None

        try:
            ctx = resolve_agent_auth(headers, client_host, self._settings_getter(), runtime)
            limiter: SlidingWindowLimiter = self._limiter_getter()
            allowed, retry_after = limiter.check(ctx.client_id, bucket="general")
            if not allowed:
                raise HTTPException(
                    status_code=429,
                    detail=f"MCP hız sınırı aşıldı. {retry_after} sn sonra tekrar deneyin.",
                    headers={"Retry-After": str(retry_after)},
                )
        except HTTPException as exc:
            body = json.dumps({"success": False, "error": exc.detail}, ensure_ascii=False).encode("utf-8")
            resp_headers = [
                (b"content-type", b"application/json; charset=utf-8"),
                (b"content-length", str(len(body)).encode("ascii")),
            ]
            for hk, hv in (exc.headers or {}).items():
                resp_headers.append((hk.lower().encode("latin-1"), str(hv).encode("latin-1")))
            await send({"type": "http.response.start", "status": exc.status_code, "headers": resp_headers})
            await send({"type": "http.response.body", "body": body})
            return

        token_var = CURRENT_AGENT_SCOPE.set(ctx.scope)
        try:
            if scope.get("path") == "/mcp/":
                scope = {**scope, "path": "/mcp"}
            await self.app(scope, receive, send)
        finally:
            CURRENT_AGENT_SCOPE.reset(token_var)
