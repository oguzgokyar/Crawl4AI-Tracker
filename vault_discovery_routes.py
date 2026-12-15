"""
Vault (Şifreli Kasa), Entegrasyon Eşleştirme ve Çok Kaynaklı Anahtar Kelime Keşif Rotaları
"""

import asyncio
import html
import json
from typing import Any, Dict, List, Optional

from aiohttp import web

from .connectors.ga4 import fetch_ga4_insights, list_ga4_properties
from .connectors.google_ads import (
    fetch_ads_search_terms,
    generate_keyword_ideas,
    list_accessible_customers,
)
from .connectors.gsc import fetch_gsc_keywords, list_gsc_sites
from .connectors.llm_client import list_cliproxy_models, test_cliproxy_connection
from .connectors.site_analyzer import analyze_site_with_llm
from .db_storage import sqlite_storage
from .google_api_pool import GoogleCustomSearchEngine
from .google_auth import (
    SCOPE_PRESETS,
    build_oauth_authorize_url,
    exchange_oauth_code,
    get_google_access_token,
    get_google_ads_credentials,
)
from .vault import mask_secret, vault_manager


STORAGE_KEY = web.AppKey("storage", object)


def _get_storage(request: web.Request):
    return request.app[STORAGE_KEY]


def _annotate_discoveries(storage, domain: str, rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    active_set = {k.strip().lower() for k in storage.get_keywords(domain)}
    excluded_set = {k.strip().lower() for k in storage.get_excluded_keywords(domain)}
    annotated = []
    for row in rows:
        kw_low = (row.get("keyword") or "").strip().lower()
        item = dict(row)
        item["in_active"] = kw_low in active_set
        item["in_excluded"] = kw_low in excluded_set
        item["pool_state"] = (
            "active" if item["in_active"] else ("excluded" if item["in_excluded"] else "new")
        )
        annotated.append(item)
    return annotated


# ── Vault CRUD & Test Handlers ───────────────────────────────────────────────


async def vault_status_handler(request: web.Request) -> web.Response:
    return web.json_response({"success": True, **vault_manager.get_vault_status()})


async def vault_list_secrets_handler(request: web.Request) -> web.Response:
    provider = request.query.get("provider", "").strip() or None
    secrets = vault_manager.list_secrets(provider=provider)
    return web.json_response({"success": True, "secrets": secrets})


async def vault_create_secret_handler(request: web.Request) -> web.Response:
    try:
        data = await request.json()
        secret = vault_manager.create_secret(
            name=data.get("name", ""),
            provider=data.get("provider", ""),
            payload=data.get("payload") or {},
            metadata=data.get("metadata") or {},
        )
        return web.json_response({"success": True, "secret": secret})
    except ValueError as e:
        return web.json_response({"success": False, "error": str(e)}, status=400)
    except Exception as e:
        return web.json_response({"success": False, "error": str(e)}, status=500)


async def vault_update_secret_handler(request: web.Request) -> web.Response:
    try:
        secret_id = int(request.match_info["id"])
        data = await request.json()
        updated = vault_manager.update_secret(
            secret_id=secret_id,
            name=data.get("name"),
            payload=data.get("payload"),
            metadata=data.get("metadata"),
        )
        if not updated:
            return web.json_response({"success": False, "error": "Vault kaydı bulunamadı."}, status=404)
        return web.json_response({"success": True, "secret": updated})
    except ValueError as e:
        return web.json_response({"success": False, "error": str(e)}, status=400)
    except Exception as e:
        return web.json_response({"success": False, "error": str(e)}, status=500)


async def vault_delete_secret_handler(request: web.Request) -> web.Response:
    try:
        secret_id = int(request.match_info["id"])
        ok = vault_manager.delete_secret(secret_id)
        return web.json_response({"success": ok})
    except Exception as e:
        return web.json_response({"success": False, "error": str(e)}, status=500)


async def vault_test_secret_handler(request: web.Request) -> web.Response:
    try:
        secret_id = int(request.match_info["id"])
        secret = vault_manager.get_secret_decrypted(secret_id)
        if not secret:
            return web.json_response({"success": False, "error": "Vault kaydı bulunamadı."}, status=404)

        provider = secret["provider"]
        if provider == "cliproxy":
            res = await test_cliproxy_connection(secret_id)
            return web.json_response({
                "success": True,
                "message": f"CLIProxyAPI bağlantısı başarılı ({res['models_count']} model).",
                "details": res,
            })

        if provider in ("google_oauth", "google_service_account"):
            token = await get_google_access_token(secret_id, force_refresh=True)
            vault_manager.mark_verified(secret_id, True)
            return web.json_response({
                "success": True,
                "message": f"Google erişim jetonu doğrulandı (token uzunluğu: {len(token)}).",
            })

        if provider == "google_ads":
            creds = get_google_ads_credentials(secret_id)
            customers = await list_accessible_customers(secret_id)
            return web.json_response({
                "success": True,
                "message": f"Google Ads bağlantısı başarılı ({len(customers)} erişilebilir hesap).",
                "customers": customers,
                "has_developer_token": bool(creds.get("developer_token")),
            })

        if provider == "google_custom_search":
            p = secret["payload"]
            res = await asyncio.to_thread(GoogleCustomSearchEngine.test_key, p["api_key"], p["cx"])
            vault_manager.mark_verified(secret_id, bool(res.get("success")), res.get("message") if not res.get("success") else None)
            return web.json_response(res)

        return web.json_response({"success": False, "error": f"Test desteklenmiyor: {provider}"}, status=400)
    except Exception as e:
        try:
            vault_manager.mark_verified(int(request.match_info["id"]), False, str(e))
        except Exception:
            pass
        return web.json_response({"success": False, "error": str(e)}, status=400)


async def vault_google_auth_url_handler(request: web.Request) -> web.Response:
    try:
        secret_id = int(request.match_info["id"])
        scope_key = request.query.get("scope", "all").strip().lower()
        scopes = SCOPE_PRESETS.get(scope_key, SCOPE_PRESETS["all"])
        proto = request.headers.get("X-Forwarded-Proto", request.scheme)
        host = request.headers.get("X-Forwarded-Host", request.host)
        redirect_uri = request.query.get("redirect_uri") or f"{proto}://{host}/api/vault/google/callback"
        url = build_oauth_authorize_url(secret_id, redirect_uri=redirect_uri, scopes=scopes)
        return web.json_response({"success": True, "auth_url": url, "redirect_uri": redirect_uri})
    except Exception as e:
        return web.json_response({"success": False, "error": str(e)}, status=400)


async def vault_google_callback_handler(request: web.Request) -> web.Response:
    error = request.query.get("error")
    if error:
        safe_err = html.escape(error)
        return web.Response(
            text=f"<html><body style='font-family:sans-serif;background:#0f172a;color:#f87171;padding:32px'><h2>Google Yetkilendirme İptal Edildi</h2><p>{safe_err}</p></body></html>",
            content_type="text/html",
            status=400,
        )

    state = request.query.get("state", "")
    code = request.query.get("code", "")
    try:
        res = await exchange_oauth_code(state=state, code=code)
        payload_js = json.dumps({"type": "google_oauth_done", "success": True, **res})
        page = f"""<!doctype html>
<html><body style="font-family:sans-serif;background:#0f172a;color:#e2e8f0;padding:32px;text-align:center">
<h2 style="color:#34d399">Google OAuth Bağlantısı Başarılı!</h2>
<p>Refresh token güvenli biçimde Vault kasasına kaydedildi. Bu pencereyi kapatabilirsiniz.</p>
<script>
if (window.opener) {{
  window.opener.postMessage({payload_js}, '*');
  setTimeout(() => window.close(), 1200);
}}
</script>
</body></html>"""
        return web.Response(text=page, content_type="text/html")
    except Exception as e:
        safe_msg = html.escape(str(e))
        return web.Response(
            text=f"<html><body style='font-family:sans-serif;background:#0f172a;color:#f87171;padding:32px'><h2>OAuth Hatası</h2><p>{safe_msg}</p></body></html>",
            content_type="text/html",
            status=400,
        )


async def vault_cliproxy_models_handler(request: web.Request) -> web.Response:
    try:
        secret_id = int(request.match_info["id"])
        models = await list_cliproxy_models(secret_id)
        return web.json_response({"success": True, "models": models})
    except Exception as e:
        return web.json_response({"success": False, "error": str(e)}, status=400)


async def vault_gsc_sites_handler(request: web.Request) -> web.Response:
    try:
        secret_id = int(request.match_info["id"])
        sites = await list_gsc_sites(secret_id)
        return web.json_response({"success": True, "sites": sites})
    except Exception as e:
        return web.json_response({"success": False, "error": str(e)}, status=400)


async def vault_ga4_properties_handler(request: web.Request) -> web.Response:
    try:
        secret_id = int(request.match_info["id"])
        props = await list_ga4_properties(secret_id)
        return web.json_response({"success": True, "properties": props})
    except Exception as e:
        return web.json_response({"success": False, "error": str(e)}, status=400)


async def vault_ads_customers_handler(request: web.Request) -> web.Response:
    try:
        secret_id = int(request.match_info["id"])
        customers = await list_accessible_customers(secret_id)
        return web.json_response({"success": True, "customers": customers})
    except Exception as e:
        return web.json_response({"success": False, "error": str(e)}, status=400)


# ── Domain Integration Mapping Handlers ──────────────────────────────────────


async def get_domain_integration_handler(request: web.Request) -> web.Response:
    domain = request.match_info.get("domain", "").strip()
    integ = sqlite_storage.get_domain_integration(domain)
    return web.json_response({"success": True, "integration": integ})


async def save_domain_integration_handler(request: web.Request) -> web.Response:
    domain = request.match_info.get("domain", "").strip()
    if not domain:
        return web.json_response({"success": False, "error": "Alan adı zorunludur."}, status=400)
    try:
        data = await request.json()
        integ = sqlite_storage.save_domain_integration(domain, data)
        return web.json_response({"success": True, "integration": integ})
    except Exception as e:
        return web.json_response({"success": False, "error": str(e)}, status=400)


# ── Keyword Discovery Handlers (Anahtar Kelime Havuzu İçi) ───────────────────


async def list_keyword_discoveries_handler(request: web.Request) -> web.Response:
    domain = request.match_info.get("domain", "").strip()
    source = request.query.get("source", "all").strip()
    status = request.query.get("status", "all").strip()
    rows = sqlite_storage.list_keyword_discoveries(domain, source=source, status=status)
    storage = _get_storage(request)
    annotated = _annotate_discoveries(storage, domain, rows)
    return web.json_response({"success": True, "domain": domain, "discoveries": annotated})


async def clear_keyword_discoveries_handler(request: web.Request) -> web.Response:
    domain = request.match_info.get("domain", "").strip()
    source = request.query.get("source", "all").strip()
    deleted = sqlite_storage.clear_keyword_discoveries(domain, source=source)
    return web.json_response({"success": True, "deleted": deleted})


async def discover_gsc_handler(request: web.Request) -> web.Response:
    domain = request.match_info.get("domain", "").strip()
    try:
        data = await request.json()
        integ = sqlite_storage.get_domain_integration(domain)
        vault_id = int(data.get("vault_id") or integ.get("gsc_vault_id") or 0)
        site_url = (data.get("site_url") or integ.get("gsc_site_url") or "").strip()
        if not vault_id:
            return web.json_response({"success": False, "error": "Search Console için Vault hesabı seçilmelidir."}, status=400)
        if not site_url:
            site_url = f"sc-domain:{domain}"

        items = await fetch_gsc_keywords(
            vault_id=vault_id,
            site_url=site_url,
            days=int(data.get("days", 28)),
            row_limit=int(data.get("row_limit", 500)),
            min_impressions=int(data.get("min_impressions", 1)),
            filter_mode=data.get("filter_mode", "all"),
        )
        payloads = [it.to_api_dict() for it in items]
        sqlite_storage.save_keyword_discoveries(domain, "gsc", payloads)
        saved_rows = sqlite_storage.list_keyword_discoveries(domain, source="gsc")
        annotated = _annotate_discoveries(_get_storage(request), domain, saved_rows)
        return web.json_response({
            "success": True,
            "source": "gsc",
            "fetched_count": len(items),
            "discoveries": annotated,
        })
    except Exception as e:
        return web.json_response({"success": False, "error": str(e)}, status=400)


async def discover_ga4_handler(request: web.Request) -> web.Response:
    domain = request.match_info.get("domain", "").strip()
    try:
        data = await request.json()
        integ = sqlite_storage.get_domain_integration(domain)
        vault_id = int(data.get("vault_id") or integ.get("ga4_vault_id") or 0)
        property_id = (data.get("property_id") or integ.get("ga4_property_id") or "").strip()
        if not vault_id or not property_id:
            return web.json_response({"success": False, "error": "GA4 için Vault hesabı ve Property ID zorunludur."}, status=400)

        res = await fetch_ga4_insights(
            vault_id=vault_id,
            property_id=property_id,
            days=int(data.get("days", 28)),
            limit=int(data.get("limit", 250)),
        )
        items = res["keywords"]
        payloads = [it.to_api_dict() for it in items]
        sqlite_storage.save_keyword_discoveries(domain, "ga4", payloads)
        saved_rows = sqlite_storage.list_keyword_discoveries(domain, source="ga4")
        annotated = _annotate_discoveries(_get_storage(request), domain, saved_rows)
        return web.json_response({
            "success": True,
            "source": "ga4",
            "fetched_count": len(items),
            "top_landing_pages": res["top_landing_pages"],
            "discoveries": annotated,
        })
    except Exception as e:
        return web.json_response({"success": False, "error": str(e)}, status=400)


async def discover_google_ads_handler(request: web.Request) -> web.Response:
    domain = request.match_info.get("domain", "").strip()
    try:
        data = await request.json()
        integ = sqlite_storage.get_domain_integration(domain)
        vault_id = int(data.get("vault_id") or integ.get("gads_vault_id") or 0)
        customer_id = (data.get("customer_id") or integ.get("gads_customer_id") or "").strip()
        login_cid = (data.get("login_customer_id") or integ.get("gads_login_customer_id") or "").strip()
        mode = (data.get("mode") or "ideas").strip().lower()

        if not vault_id or not customer_id:
            return web.json_response({"success": False, "error": "Google Ads için Vault kaydı ve Müşteri (Customer) ID zorunludur."}, status=400)

        if mode == "search_terms":
            items = await fetch_ads_search_terms(
                vault_id=vault_id,
                customer_id=customer_id,
                days=int(data.get("days", 30)),
                limit=int(data.get("limit", 300)),
                login_customer_id=login_cid,
            )
        else:
            raw_seeds = data.get("seed_keywords") or []
            if isinstance(raw_seeds, str):
                raw_seeds = [s.strip() for s in raw_seeds.replace("\n", ",").split(",") if s.strip()]
            items = await generate_keyword_ideas(
                vault_id=vault_id,
                customer_id=customer_id,
                domain_url=data.get("domain_url") or domain,
                seed_keywords=raw_seeds,
                location_code=data.get("location", "tr"),
                language_code=data.get("language", "tr"),
                limit=int(data.get("limit", 200)),
                login_customer_id=login_cid,
            )

        payloads = [it.to_api_dict() for it in items]
        sqlite_storage.save_keyword_discoveries(domain, "google_ads", payloads)
        saved_rows = sqlite_storage.list_keyword_discoveries(domain, source="google_ads")
        annotated = _annotate_discoveries(_get_storage(request), domain, saved_rows)
        return web.json_response({
            "success": True,
            "source": "google_ads",
            "mode": mode,
            "fetched_count": len(items),
            "discoveries": annotated,
        })
    except Exception as e:
        return web.json_response({"success": False, "error": str(e)}, status=400)


async def discover_llm_handler(request: web.Request) -> web.Response:
    domain = request.match_info.get("domain", "").strip()
    try:
        data = await request.json()
        integ = sqlite_storage.get_domain_integration(domain)
        vault_id = int(data.get("vault_id") or integ.get("llm_vault_id") or 0)
        if not vault_id:
            return web.json_response({"success": False, "error": "LLM taraması için CLIProxyAPI Vault profili seçilmelidir."}, status=400)

        storage = _get_storage(request)
        existing = storage.get_keywords(domain)
        excluded = storage.get_excluded_keywords(domain)

        res = await analyze_site_with_llm(
            vault_id=vault_id,
            domain=domain,
            max_pages=int(data.get("max_pages", 15)),
            sitemap_url=data.get("sitemap_url"),
            priority_paths=data.get("priority_paths"),
            existing_keywords=existing,
            excluded_keywords=excluded,
            language=data.get("language", "tr"),
            model=(data.get("model") or integ.get("llm_model") or "").strip() or None,
            target_count=int(data.get("target_count", 30)),
            extra_instructions=data.get("extra_instructions", ""),
        )

        items = res["keywords"]
        payloads = [it.to_api_dict() for it in items]
        sqlite_storage.save_keyword_discoveries(domain, "llm", payloads)
        saved_rows = sqlite_storage.list_keyword_discoveries(domain, source="llm")
        annotated = _annotate_discoveries(storage, domain, saved_rows)
        return web.json_response({
            "success": True,
            "source": "llm",
            "model": res["model"],
            "pages_scanned": res["pages_scanned"],
            "scanned_urls": res["urls"],
            "fetched_count": len(items),
            "discoveries": annotated,
        })
    except Exception as e:
        return web.json_response({"success": False, "error": str(e)}, status=400)


async def apply_keyword_discoveries_handler(request: web.Request) -> web.Response:
    domain = request.match_info.get("domain", "").strip()
    try:
        data = await request.json()
        action = (data.get("action") or "add").strip().lower()
        selected = [k.strip() for k in (data.get("keywords") or []) if isinstance(k, str) and k.strip()]
        if not selected:
            return web.json_response({"success": False, "error": "En az bir anahtar kelime seçilmelidir."}, status=400)

        storage = _get_storage(request)
        active = storage.get_keywords(domain)
        excluded = storage.get_excluded_keywords(domain)

        if action == "add":
            active_low = {k.lower() for k in active}
            excluded_filtered = [k for k in excluded if k.lower() not in {s.lower() for s in selected}]
            added_count = 0
            for kw in selected:
                if kw.lower() not in active_low:
                    active.append(kw)
                    active_low.add(kw.lower())
                    added_count += 1
            storage.save_keywords(domain, active)
            if len(excluded_filtered) != len(excluded):
                storage.save_excluded_keywords(domain, excluded_filtered)
            sqlite_storage.update_keyword_discovery_status(domain, selected, "added")
            return web.json_response({
                "success": True,
                "action": "add",
                "applied_count": added_count,
                "keywords": storage.get_keywords(domain),
                "excluded": storage.get_excluded_keywords(domain),
            })

        if action == "exclude":
            ex_low = {k.lower() for k in excluded}
            sel_low = {s.lower() for s in selected}
            active_filtered = [k for k in active if k.lower() not in sel_low]
            for kw in selected:
                if kw.lower() not in ex_low:
                    excluded.append(kw)
                    ex_low.add(kw.lower())
            storage.save_keywords(domain, active_filtered)
            storage.save_excluded_keywords(domain, excluded)
            sqlite_storage.update_keyword_discovery_status(domain, selected, "ignored")
            return web.json_response({
                "success": True,
                "action": "exclude",
                "applied_count": len(selected),
                "keywords": storage.get_keywords(domain),
                "excluded": storage.get_excluded_keywords(domain),
            })

        return web.json_response({"success": False, "error": f"Geçersiz işlem: {action}"}, status=400)
    except Exception as e:
        return web.json_response({"success": False, "error": str(e)}, status=400)


# ── Google Custom Search API Havuzu Rotaları (Mevcut Ayarlar Sayfası İçin) ────


async def list_google_keys_handler(request: web.Request) -> web.Response:
    keys = sqlite_storage.list_google_api_keys()
    safe_keys = []
    total_cap = 0
    total_used = 0
    active_cnt = 0
    for k in keys:
        limit = int(k.get("daily_limit") or 100)
        used = int(k.get("usage_today") or 0)
        remaining = max(0, limit - used)
        if k.get("is_active"):
            active_cnt += 1
            total_cap += limit
            total_used += used
        safe_keys.append({
            "id": k["id"],
            "name": k["name"],
            "api_key_masked": mask_secret(k["api_key"]),
            "cx": k["cx"],
            "daily_limit": limit,
            "usage_today": used,
            "remaining": remaining,
            "is_active": bool(k["is_active"]),
            "last_error": k.get("last_error"),
            "created_at": k.get("created_at"),
        })
    return web.json_response({
        "success": True,
        "keys": safe_keys,
        "total_keys": len(safe_keys),
        "active_keys": active_cnt,
        "total_capacity": total_cap,
        "total_used": total_used,
        "total_remaining": max(0, total_cap - total_used),
    })


async def add_google_key_handler(request: web.Request) -> web.Response:
    try:
        data = await request.json()
        name = (data.get("name") or "").strip()
        api_key = (data.get("api_key") or "").strip()
        cx = (data.get("cx") or "").strip()
        daily_limit = int(data.get("daily_limit", 100))
        if not name or not api_key or not cx:
            return web.json_response({"success": False, "error": "Tanım, API Key ve CX ID zorunludur."}, status=400)
        key_id = sqlite_storage.add_google_api_key(name, api_key, cx, daily_limit)
        return web.json_response({"success": True, "id": key_id})
    except Exception as e:
        return web.json_response({"success": False, "error": str(e)}, status=400)


async def test_google_key_handler(request: web.Request) -> web.Response:
    try:
        data = await request.json()
        key_id = data.get("id")
        if key_id:
            keys = sqlite_storage.list_google_api_keys()
            match = next((k for k in keys if k["id"] == int(key_id)), None)
            if not match:
                return web.json_response({"success": False, "message": "Anahtar bulunamadı."}, status=404)
            api_key, cx = match["api_key"], match["cx"]
        else:
            api_key = (data.get("api_key") or "").strip()
            cx = (data.get("cx") or "").strip()

        res = await asyncio.to_thread(GoogleCustomSearchEngine.test_key, api_key, cx)
        if key_id and not res.get("success"):
            sqlite_storage.increment_google_key_usage(int(key_id), count=0, error_msg=res.get("message"))
        return web.json_response(res)
    except Exception as e:
        return web.json_response({"success": False, "message": str(e)}, status=400)


async def delete_google_key_handler(request: web.Request) -> web.Response:
    try:
        key_id = int(request.match_info["id"])
        ok = sqlite_storage.delete_google_api_key(key_id)
        return web.json_response({"success": ok})
    except Exception as e:
        return web.json_response({"success": False, "error": str(e)}, status=400)


# ── Router Setup ─────────────────────────────────────────────────────────────


def setup_vault_and_discovery(app: web.Application) -> None:
    """Vault, entegrasyon eşleştirme ve anahtar kelime keşif rotalarını bağlar."""
    # Vault
    app.router.add_get("/api/vault/status", vault_status_handler)
    app.router.add_get("/api/vault/secrets", vault_list_secrets_handler)
    app.router.add_post("/api/vault/secrets", vault_create_secret_handler)
    app.router.add_put("/api/vault/secrets/{id}", vault_update_secret_handler)
    app.router.add_delete("/api/vault/secrets/{id}", vault_delete_secret_handler)
    app.router.add_post("/api/vault/secrets/{id}/test", vault_test_secret_handler)
    app.router.add_get("/api/vault/google/auth-url/{id}", vault_google_auth_url_handler)
    app.router.add_get("/api/vault/google/callback", vault_google_callback_handler)
    app.router.add_get("/api/vault/cliproxy/{id}/models", vault_cliproxy_models_handler)
    app.router.add_get("/api/vault/google/{id}/gsc-sites", vault_gsc_sites_handler)
    app.router.add_get("/api/vault/google/{id}/ga4-properties", vault_ga4_properties_handler)
    app.router.add_get("/api/vault/google/{id}/ads-customers", vault_ads_customers_handler)

    # Domain Integration Mapping
    app.router.add_get("/api/integrations/{domain}", get_domain_integration_handler)
    app.router.add_post("/api/integrations/{domain}", save_domain_integration_handler)

    # Keyword Discovery
    app.router.add_get("/api/keywords/{domain}/discoveries", list_keyword_discoveries_handler)
    app.router.add_delete("/api/keywords/{domain}/discoveries", clear_keyword_discoveries_handler)
    app.router.add_post("/api/keywords/{domain}/discover/gsc", discover_gsc_handler)
    app.router.add_post("/api/keywords/{domain}/discover/ga4", discover_ga4_handler)
    app.router.add_post("/api/keywords/{domain}/discover/google-ads", discover_google_ads_handler)
    app.router.add_post("/api/keywords/{domain}/discover/llm", discover_llm_handler)
    app.router.add_post("/api/keywords/{domain}/discover/apply", apply_keyword_discoveries_handler)

    # Existing Google Custom Search API Pool routes
    app.router.add_get("/api/settings/google-keys", list_google_keys_handler)
    app.router.add_post("/api/settings/google-keys", add_google_key_handler)
    app.router.add_post("/api/settings/google-keys/test", test_google_key_handler)
    app.router.add_delete("/api/settings/google-keys/{id}", delete_google_key_handler)
