"""
IndexNow Fast Indexing and Backlink Pilot API Routes & Handlers
"""

import os
import asyncio
from aiohttp import web
from seo_rank_tracker.db_storage import sqlite_storage
from seo_rank_tracker.indexnow import (
    parse_sitemap_urls,
    verify_indexnow_key_on_site,
    submit_to_indexnow,
)
from seo_rank_tracker.backlink_bridge import (
    load_targets_catalog,
    execute_single_submission,
    SCREENSHOTS_DIR
)

# ── IndexNow Handlers ────────────────────────────────────────────────────────

async def indexnow_get_key_handler(request):
    domain = request.match_info.get("domain", "")
    key_info = sqlite_storage.get_or_create_indexnow_key(domain)
    return web.json_response(key_info)

async def indexnow_save_key_handler(request):
    domain = request.match_info.get("domain", "")
    try:
        data = await request.json()
        api_key = data.get("api_key", "").strip()
        key_location = data.get("key_location", "").strip()
        if not api_key:
            return web.json_response({"success": False, "error": "API anahtarı boş olamaz."})
        sqlite_storage.save_indexnow_key(domain, api_key, key_location if key_location else None)
        return web.json_response({"success": True, "message": "IndexNow anahtarı kaydedildi."})
    except Exception as e:
        return web.json_response({"success": False, "error": str(e)})

async def indexnow_verify_key_handler(request):
    domain = request.match_info.get("domain", "")
    key_info = sqlite_storage.get_or_create_indexnow_key(domain)
    res = await asyncio.to_thread(
        verify_indexnow_key_on_site,
        domain=domain,
        api_key=key_info["api_key"],
        key_location=key_info.get("key_location")
    )
    return web.json_response(res)

async def indexnow_parse_sitemap_handler(request):
    try:
        data = await request.json()
        sitemap_url = data.get("sitemap_url", "").strip()
        if not sitemap_url:
            return web.json_response({"success": False, "error": "Sitemap URL'si zorunludur."})
        urls = await asyncio.to_thread(parse_sitemap_urls, sitemap_url=sitemap_url, max_urls=2000)
        return web.json_response({
            "success": True,
            "sitemap_url": sitemap_url,
            "total_urls": len(urls),
            "urls": urls
        })
    except Exception as e:
        return web.json_response({"success": False, "error": str(e)})

async def indexnow_submit_handler(request):
    try:
        data = await request.json()
        domain = data.get("domain", "").strip()
        sitemap_url = data.get("sitemap_url", "").strip()
        urls = data.get("urls", [])

        if not domain or not urls:
            return web.json_response({"success": False, "error": "Alan adı ve en az bir URL zorunludur."})

        key_info = sqlite_storage.get_or_create_indexnow_key(domain)
        api_key = key_info["api_key"]
        key_location = key_info.get("key_location")

        res = await asyncio.to_thread(
            submit_to_indexnow,
            domain=domain,
            api_key=api_key,
            urls=urls,
            key_location=key_location
        )

        sub_id = sqlite_storage.record_indexnow_submission(
            domain=domain,
            sitemap_url=sitemap_url,
            total_urls=len(urls),
            status_code=res["status_code"],
            status_text=res["status_text"],
            response_body=res["response_body"],
            submitted_urls=urls
        )

        res["submission_id"] = sub_id
        return web.json_response(res)
    except Exception as e:
        return web.json_response({"success": False, "error": str(e)})

async def indexnow_history_handler(request):
    domain = request.match_info.get("domain", "")
    history = sqlite_storage.get_indexnow_history(domain, limit=50)
    return web.json_response({"domain": domain, "history": history})

async def indexnow_submission_detail_handler(request):
    domain = request.match_info.get("domain", "")
    sub_id = int(request.match_info.get("id", "0"))
    detail = sqlite_storage.get_indexnow_submission_detail(domain, sub_id)
    if not detail:
        return web.json_response({"success": False, "error": "Kayıt bulunamadı."}, status=404)
    return web.json_response({"success": True, "detail": detail})

async def indexnow_delete_submission_handler(request):
    domain = request.match_info.get("domain", "")
    sub_id = int(request.match_info.get("id", "0"))
    success = sqlite_storage.delete_indexnow_submission(domain, sub_id)
    return web.json_response({"success": success})

# ── Backlink Pilot Handlers ──────────────────────────────────────────────────

async def backlink_get_profile_handler(request):
    domain = request.match_info.get("domain", "")
    profile = sqlite_storage.get_or_create_backlink_profile(domain)
    return web.json_response(profile)

async def backlink_save_profile_handler(request):
    domain = request.match_info.get("domain", "")
    try:
        data = await request.json()
        sqlite_storage.save_backlink_profile(domain, data)
        return web.json_response({"success": True, "message": "Backlink profili güncellendi."})
    except Exception as e:
        return web.json_response({"success": False, "error": str(e)})

async def backlink_get_targets_handler(request):
    targets = await asyncio.to_thread(load_targets_catalog)
    return web.json_response({"targets": targets, "total": len(targets)})

async def backlink_submit_handler(request):
    try:
        data = await request.json()
        domain = data.get("domain", "").strip()
        target_name = data.get("site_name", "").strip()
        target_url = data.get("target_url", "").strip()

        if not domain or not target_url:
            return web.json_response({"success": False, "error": "Alan adı ve hedef dizin URL'si zorunludur."})

        profile = sqlite_storage.get_or_create_backlink_profile(domain)

        res = await asyncio.to_thread(
            execute_single_submission,
            domain=domain,
            target_name=target_name or domain,
            target_url=target_url,
            profile=profile
        )

        sub_id = sqlite_storage.record_backlink_submission(
            domain=domain,
            site_name=res["site_name"],
            target_url=res["target_url"],
            status=res["status"],
            status_text=res["status_text"],
            screenshot_path=res.get("screenshot_path"),
            response_notes=res.get("response_notes")
        )
        res["submission_id"] = sub_id
        return web.json_response(res)
    except Exception as e:
        return web.json_response({"success": False, "error": str(e)})

async def backlink_history_handler(request):
    domain = request.match_info.get("domain", "")
    history = sqlite_storage.get_backlink_history(domain, limit=50)
    return web.json_response({"domain": domain, "history": history})

async def backlink_delete_submission_handler(request):
    domain = request.match_info.get("domain", "")
    sub_id = int(request.match_info.get("id", "0"))
    success = sqlite_storage.delete_backlink_submission(domain, sub_id)
    return web.json_response({"success": success})

async def backlink_screenshot_handler(request):
    filename = request.match_info.get("filename", "")
    safe_name = os.path.basename(filename)
    path = os.path.join(SCREENSHOTS_DIR, safe_name)
    if os.path.exists(path) and safe_name.endswith(".png"):
        with open(path, "rb") as f:
            return web.Response(body=f.read(), content_type="image/png")
    return web.Response(status=404, text="Ekran görüntüsü bulunamadı.")

def setup_indexnow_backlinks(app: web.Application) -> None:
    """IndexNow ve Backlink Pilot rotalarını uygulamaya bağlar."""
    app.router.add_get("/api/indexnow/key/{domain}", indexnow_get_key_handler)
    app.router.add_post("/api/indexnow/key/{domain}", indexnow_save_key_handler)
    app.router.add_get("/api/indexnow/verify/{domain}", indexnow_verify_key_handler)
    app.router.add_post("/api/indexnow/sitemap-urls", indexnow_parse_sitemap_handler)
    app.router.add_post("/api/indexnow/submit", indexnow_submit_handler)
    app.router.add_get("/api/indexnow/history/{domain}", indexnow_history_handler)
    app.router.add_get("/api/indexnow/history/{domain}/{id}", indexnow_submission_detail_handler)
    app.router.add_delete("/api/indexnow/history/{domain}/{id}", indexnow_delete_submission_handler)

    app.router.add_get("/api/backlink/profile/{domain}", backlink_get_profile_handler)
    app.router.add_post("/api/backlink/profile/{domain}", backlink_save_profile_handler)
    app.router.add_get("/api/backlink/targets", backlink_get_targets_handler)
    app.router.add_post("/api/backlink/submit", backlink_submit_handler)
    app.router.add_get("/api/backlink/history/{domain}", backlink_history_handler)
    app.router.add_delete("/api/backlink/history/{domain}/{id}", backlink_delete_submission_handler)
    app.router.add_get("/backlink-screenshots/{filename}", backlink_screenshot_handler)
