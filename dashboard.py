"""
SEO Rank Tracker - Modern Web Dashboard & Integrated Scheduler (AioHTTP)
Modular Architecture:
- Core SEO tracker, project management, and scheduling stay here.
- Host automation & IPC bridges (Google Vids, Canva, TikTok, TTS, Studio, noVNC) -> host_bridges.py
- Reverse proxies (FileBrowser, Growth Agent, Scraper) & Disk Analyzer -> proxies_and_tools.py
- IndexNow & Backlink Pilot -> indexnow_backlinks.py
"""

import os
import sys
import json
import asyncio
import importlib.util
from datetime import datetime, timedelta
from typing import Set, Dict, Any, List, Optional
from aiohttp import web, WSMsgType

# Klasör adından bağımsız (seo_rank_tracker, Crawl4AI-Tracker, Vitrin vb.) paket yükleme
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_PARENT_DIR = os.path.dirname(_THIS_DIR)
if _PARENT_DIR not in sys.path:
    sys.path.insert(0, _PARENT_DIR)
if "seo_rank_tracker" not in sys.modules:
    _init_file = os.path.join(_THIS_DIR, "__init__.py")
    if os.path.isfile(_init_file):
        _spec = importlib.util.spec_from_file_location(
            "seo_rank_tracker",
            _init_file,
            submodule_search_locations=[_THIS_DIR],
        )
        if _spec and _spec.loader:
            _mod = importlib.util.module_from_spec(_spec)
            sys.modules["seo_rank_tracker"] = _mod
            _spec.loader.exec_module(_mod)

from seo_rank_tracker.config import DEVICE_PROFILES, LOCATIONS, LANGUAGES, DEFAULT_MAX_RESULTS, DEFAULT_DELAY_SECONDS
from seo_rank_tracker.engines import AVAILABLE_ENGINES, get_engine
from seo_rank_tracker.storage import StorageManager
from seo_rank_tracker.scheduling import UTC, in_window
from seo_rank_tracker.tracker import SeoRankTracker
from seo_rank_tracker.db_storage import sqlite_storage
from seo_rank_tracker.browser_runtime import MODE as BROWSER_MODE, SEO as _SEO_RUNTIME, is_server_mode

from seo_rank_tracker.indexnow_backlinks import (
    setup_indexnow_backlinks,
    indexnow_get_key_handler,
    indexnow_save_key_handler,
    indexnow_verify_key_handler,
    indexnow_parse_sitemap_handler,
    indexnow_submit_handler,
    indexnow_history_handler,
    indexnow_submission_detail_handler,
    indexnow_delete_submission_handler,
    backlink_get_profile_handler,
    backlink_save_profile_handler,
    backlink_get_targets_handler,
    backlink_submit_handler,
    backlink_history_handler,
    backlink_delete_submission_handler,
    backlink_screenshot_handler,
)
from seo_rank_tracker.vault_discovery_routes import STORAGE_KEY, setup_vault_and_discovery


def _legacy_host_bridges_enabled() -> bool:
    return (os.environ.get("SEO_ENABLE_LEGACY_HOST_BRIDGES") or "").strip().lower() in ("1", "true", "yes")


def _scheduler_enabled() -> bool:
    raw = (os.environ.get("SEO_ENABLE_SCHEDULER") or "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def _configured_novnc_url() -> str:
    return (os.environ.get("SEO_NOVNC_URL") or "").strip()

storage = StorageManager()

# Aktif WebSocket bağlantıları ve tarama durumu
active_websockets: Set[web.WebSocketResponse] = set()
is_scanning = False
is_background_scheduled_scan = False
stop_requested = False
paused_scan_context: Optional[Dict[str, Any]] = None
current_scan_status: Dict[str, Any] = {
    "is_scanning": False,
    "domain": None,
    "engines": [],
    "devices": [],
    "search_type": "web",
    "total_keywords": 0,
    "completed_keywords": 0,
    "current_keyword": None,
    "current_engine": None,
    "current_device": None,
    "phase_title": "",
    "logs": [],
    "started_at": None
}

HTML_PATH = os.path.join(os.path.dirname(__file__), "templates", "dashboard.html")

def get_html_content() -> str:
    if os.path.exists(HTML_PATH):
        with open(HTML_PATH, "r", encoding="utf-8") as f:
            return f.read()
    return "<h1>Dashboard HTML şablonu bulunamadı.</h1>"

# ── SEO Dashboard Handlers ───────────────────────────────────────────────────

async def index_handler(request):
    return web.Response(text=get_html_content(), content_type="text/html")

async def list_domains_handler(request):
    base_dir = storage.base_dir
    domains = []
    if os.path.exists(base_dir):
        for name in os.listdir(base_dir):
            domain_path = os.path.join(base_dir, name)
            if os.path.isdir(domain_path) and not name.startswith("."):
                domains.append(name)
    return web.json_response(sorted(domains))

async def create_project_handler(request):
    try:
        data = await request.json()
        domain = data.get("domain", "").strip()
        keywords = data.get("keywords", [])
        if not domain:
            return web.json_response({"success": False, "error": "Alan adı zorunludur."})
        res = storage.create_project(domain, keywords)
        return web.json_response({"success": True, "project": res})
    except Exception as e:
        return web.json_response({"success": False, "error": str(e)})

async def delete_project_handler(request):
    domain = request.match_info.get("domain", "").strip()
    if not domain:
        return web.json_response({"success": False, "error": "Alan adı zorunludur."})
    success = storage.delete_project(domain)
    return web.json_response({"success": success})

async def scan_status_handler(request):
    return web.json_response(current_scan_status)

async def scan_stop_handler(request):
    global stop_requested, paused_scan_context, is_scanning, current_scan_status
    stop_requested = True
    paused_scan_context = None
    is_scanning = False
    current_scan_status["is_scanning"] = False
    current_scan_status["paused_for_captcha"] = False
    current_scan_status["blocked_keyword"] = None
    current_scan_status["phase_title"] = "Tarama kullanıcı tarafından durduruldu"
    current_scan_status["scan_state"] = "idle"
    await broadcast_ws({
        "type": "stopping",
        "message": "Tarama durduruldu ve sıfırlandı.",
        "status": current_scan_status
    })
    return web.json_response({"success": True, "message": "Tarama durduruldu ve sıfırlandı."})

async def get_rankings_handler(request):
    domain = request.match_info.get("domain", "")
    engine = request.query.get("engine", "").strip()
    search_type = request.query.get("search_type", "web").strip()
    data = storage.load_previous_data(domain, engine=engine if engine else None, search_type=search_type)
    return web.json_response(data)

async def list_history_handler(request):
    domain = request.match_info.get("domain", "")
    records = storage.list_history_records(domain)
    return web.json_response(records)

async def get_history_file_handler(request):
    domain = request.match_info.get("domain", "")
    filename = request.match_info.get("filename", "")
    data = storage.load_history_record(domain, filename)
    return web.json_response(data)

async def delete_history_file_handler(request):
    domain = request.match_info.get("domain", "")
    filename = request.match_info.get("filename", "")
    success = storage.delete_history_record(domain, filename)
    return web.json_response({"success": success})

async def clear_scan_logs_handler(request):
    global current_scan_status
    current_scan_status["logs"] = []
    current_scan_status["completed_steps"] = 0
    current_scan_status["total_steps"] = 0
    await broadcast_ws({
        "type": "clear",
        "status": current_scan_status
    })
    return web.json_response({"success": True})

async def get_keywords_handler(request):
    domain = request.match_info.get("domain", "")
    keywords = storage.get_keywords(domain)
    excluded = storage.get_excluded_keywords(domain)
    return web.json_response({"domain": domain, "keywords": keywords, "excluded": excluded})

async def save_keywords_handler(request):
    domain = request.match_info.get("domain", "")
    try:
        data = await request.json()
        keywords = data.get("keywords", [])
        excluded = data.get("excluded")
        success = storage.save_keywords(domain, keywords)
        if excluded is not None:
            storage.save_excluded_keywords(domain, excluded)
        return web.json_response({"success": success, "count": len(keywords)})
    except Exception as e:
        return web.json_response({"success": False, "error": str(e)})

async def get_excluded_keywords_handler(request):
    domain = request.match_info.get("domain", "")
    excluded = storage.get_excluded_keywords(domain)
    return web.json_response({"domain": domain, "excluded": excluded})

async def save_excluded_keywords_handler(request):
    domain = request.match_info.get("domain", "")
    try:
        data = await request.json()
        excluded = data.get("excluded", [])
        success = storage.save_excluded_keywords(domain, excluded)
        return web.json_response({"success": success, "count": len(excluded)})
    except Exception as e:
        return web.json_response({"success": False, "error": str(e)})

async def get_schedule_handler(request):
    domain = request.match_info.get("domain", "")
    sched = storage.get_schedule(domain)
    return web.json_response(sched)

async def save_schedule_handler(request):
    domain = request.match_info.get("domain", "")
    try:
        data = await request.json()
        success = storage.save_schedule(domain, data)
        return web.json_response({"success": success, "schedule": storage.get_schedule(domain)}, status=200 if success else 500)
    except ValueError as e:
        return web.json_response({"success": False, "error": str(e)}, status=400)
    except Exception as e:
        return web.json_response({"success": False, "error": str(e)}, status=500)

async def list_schedules_handler(request):
    schedules = storage.get_all_schedules()
    return web.json_response(schedules)

async def download_csv_handler(request):
    domain = request.match_info.get("domain", "")
    path = os.path.join(storage.get_domain_dir(domain), "current_rankings.csv")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8-sig") as f:
            content = f.read()
        return web.Response(
            text=content,
            content_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{domain}_rankings.csv"'}
        )
    return web.Response(status=404, text="CSV bulunamadı")

async def download_md_handler(request):
    domain = request.match_info.get("domain", "")
    path = os.path.join(storage.get_domain_dir(domain), "current_rankings.md")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            content = f.read()
        return web.Response(text=content, content_type="text/plain; charset=utf-8")
    return web.Response(status=404, text="Markdown bulunamadı")

async def websocket_handler(request):
    ws = web.WebSocketResponse()
    await ws.prepare(request)
    active_websockets.add(ws)
    try:
        async for msg in ws:
            if msg.type == WSMsgType.TEXT:
                pass
    finally:
        active_websockets.remove(ws)
    return ws

async def broadcast_ws(payload: dict):
    msg = json.dumps(payload)
    for ws in list(active_websockets):
        try:
            if not ws.closed:
                await ws.send_str(msg)
        except Exception:
            active_websockets.discard(ws)

async def scan_handler(request):
    global is_scanning, is_background_scheduled_scan, stop_requested

    data = await request.json()
    domain = data.get("domain", "").strip()

    if is_scanning:
        if is_background_scheduled_scan:
            print("⚠️ [Scan] Kullanıcı manuel tarama başlattı. Arka plan zamanlayıcı taraması durdurulup kullanıcıya öncelik veriliyor...")
            stop_requested = True
            for _ in range(15):
                await asyncio.sleep(0.2)
                if not is_scanning:
                    break
        else:
            return web.json_response({"success": False, "error": "Zaten devam eden bir kullanıcı tarama işlemi var. Lütfen bitmesini bekleyin veya 'Taramayı Durdur' butonunu kullanın."})

    if is_scanning:
        return web.json_response({"success": False, "error": "Önceki tarama sonlandırılıyor, lütfen 3-5 saniye sonra tekrar deneyin."})

    engines = data.get("engines")
    if not engines:
        eng = data.get("engine", "duckduckgo")
        engines = [eng] if isinstance(eng, str) else eng

    devices = data.get("devices")
    if not devices:
        dev = data.get("device", "desktop")
        if dev == "both":
            devices = ["desktop", "mobile"]
        else:
            devices = [dev] if isinstance(dev, str) else dev

    location = data.get("location", "tr")
    language = data.get("language", "tr")
    search_type = data.get("search_type", "web")
    try:
        limit = int(data.get("limit") or DEFAULT_MAX_RESULTS)
    except (TypeError, ValueError):
        limit = DEFAULT_MAX_RESULTS
    limit = max(1, min(limit, 100))
    keywords = data.get("keywords", [])

    if not domain or not keywords:
        return web.json_response({"success": False, "error": "Alan adı ve anahtar kelimeler zorunludur."})

    is_scanning = True
    is_background_scheduled_scan = False
    stop_requested = False
    current_scan_status.update(is_scanning=True, scan_state="queued", domain=domain, started_at=None)
    asyncio.create_task(execute_scan_background(domain, engines, devices, location, language, keywords, search_type, limit=limit, reserved=True))
    return web.json_response({"success": True, "message": "Tarama başlatıldı."})

async def execute_scan_background(domain, engines, devices, location, language, keywords, search_type="web", limit=DEFAULT_MAX_RESULTS, scheduled_settings=None, clock=None, on_started=None, resume_context=None, reserved=False):
    global is_scanning, stop_requested, current_scan_status
    clock = clock or (lambda: datetime.now(UTC))
    if not reserved and globals().get('is_scanning', False):
        return {'outcome': 'busy', 'error': 'Başka bir tarama sırada veya çalışıyor'}
    if not reserved and scheduled_settings and not in_window(scheduled_settings, clock()):
        return {'outcome':'paused_window','remaining_keywords':keywords,
                'resume_context':resume_context or {'engine':engines,'device':devices,'location':location,'language':language}}
    is_scanning = True
    if not reserved:
        stop_requested = False
    window_closed = False
    actually_started = False
    scan_errors = []
    def should_stop_scan():
        nonlocal window_closed
        if scheduled_settings and not in_window(scheduled_settings, clock()):
            window_closed = True
        return stop_requested or window_closed
    try:
        if isinstance(engines, str):
            engines = [engines]
        if isinstance(devices, str):
            devices = ["desktop", "mobile"] if devices == "both" else [devices]

        phases = (resume_context or {}).get('phases') or [dict(engine=eng,device=dev,keywords=list(keywords)) for eng in engines for dev in devices]
        combos = [(phase['engine'],phase['device']) for phase in phases]
        total_combos = len(combos)
        total_steps = sum(len(phase['keywords']) for phase in phases)

        current_scan_status = {
            "is_scanning": True,
            "domain": domain,
            "engines": engines,
            "devices": devices,
            "limit": limit,
            "max_rank": limit,
            "search_type": search_type,
            "total_keywords": len(keywords),
            "total_steps": total_steps,
            "completed_steps": 0,
            "current_keyword": None,
            "current_engine": None,
            "current_device": None,
            "phase_title": "Başlatılıyor...",
            "logs": [],
            "started_at": None,
            "scan_state": "queued"
        }

        async def on_acquired():
            nonlocal actually_started
            if should_stop_scan():
                return False
            if not actually_started:
                if on_started:
                    on_started()
                actually_started = True
                current_scan_status["started_at"] = clock().isoformat()
                current_scan_status["scan_state"] = "running"
                await broadcast_ws({"type": "start", "status": current_scan_status})
            return True

        await broadcast_ws({"type": "queued", "status": current_scan_status})

        global_step_idx = 0
        for combo_idx, (engine_name, device) in enumerate(combos, 1):
            keywords = phases[combo_idx-1]['keywords']
            if stop_requested:
                break

            try:
                engine = get_engine(engine_name)
            except Exception as e:
                return {"outcome": "failed", "error": str(e)}

            phase_label = f"{engine.display_name} ({'Mobil' if device == 'mobile' else 'Masaüstü'}) [{search_type.upper()}]"
            current_scan_status["phase_title"] = phase_label
            current_scan_status["current_engine"] = engine_name
            current_scan_status["current_device"] = device
            await broadcast_ws({"type": "phase_change", "status": current_scan_status})

            completed_indices = []
            tracker = SeoRankTracker(
                engine=engine,
                domain=domain,
                keywords=keywords,
                device=device,
                location=location,
                language=language,
                max_rank=limit,
                delay_seconds=DEFAULT_DELAY_SECONDS,
                search_type=search_type
            )

            def on_progress(idx, total, kw, res):
                nonlocal global_step_idx
                global_step_idx += 1
                sf_dict = {}
                if hasattr(res, "serp_features") and res.serp_features:
                    sf = res.serp_features
                    sf_dict = {
                        "maps": sf.maps,
                        "maps_position": sf.maps_position,
                        "featured_snippet": sf.featured_snippet,
                        "images_pack": sf.images_pack,
                        "video_pack": sf.video_pack,
                        "social_profiles": sf.social_profiles,
                        "ai_overview": sf.ai_overview
                    }

                res_dict = {
                    "keyword": res.keyword,
                    "engine": engine_name,
                    "device": device,
                    "found": res.found,
                    "rank": res.rank,
                    "max_rank": limit,
                    "url": res.url,
                    "search_type": getattr(res, "search_type", "web"),
                    "serp_features": sf_dict,
                    "top_competitors": [
                        {"domain": c.domain, "url": c.url, "rank": c.rank} for c in res.top_competitors
                    ]
                }

                current_scan_status["completed_steps"] = global_step_idx
                current_scan_status["current_keyword"] = kw
                log_entry = {
                    "keyword": kw,
                    "engine": engine_name,
                    "device": device,
                    "found": res.found,
                    "rank": res.rank,
                    "max_rank": limit,
                    "time": datetime.now().strftime("%H:%M:%S")
                }
                current_scan_status["logs"].insert(0, log_entry)
                if len(current_scan_status["logs"]) > 50:
                    current_scan_status["logs"].pop()

                asyncio.create_task(broadcast_ws({
                    "type": "progress",
                    "index": idx,
                    "total": total,
                    "global_index": global_step_idx,
                    "global_total": total_steps,
                    "keyword": kw,
                    "engine": engine_name,
                    "device": device,
                    "combo_index": combo_idx,
                    "combo_total": total_combos,
                    "phase_title": phase_label,
                    "result": res_dict,
                    "status": current_scan_status
                }))

            results = await tracker.run_scan(
                on_progress=on_progress,
                should_stop=should_stop_scan,
                on_acquired=on_acquired
            )

            if getattr(tracker, "captcha_blocked", False):
                global paused_scan_context
                clean_results = [r for r in results if not (r.title and "⛔ Google CAPTCHA" in r.title)]
                if clean_results:
                    storage.save_run_results(
                        domain=domain,
                        engine_name=engine_name,
                        device=device,
                        location=location,
                        language=language,
                        results=clean_results,
                        max_rank=limit,
                        search_type=search_type
                    )

                processed_count = len(clean_results)
                remaining_kws = keywords[processed_count:] if processed_count < len(keywords) else [tracker.blocked_keyword]

                blocked_url = getattr(tracker, "blocked_url", None) or engine.build_search_url(
                    keyword=tracker.blocked_keyword or "seo",
                    location=location,
                    language=language,
                    num_results=limit,
                    search_type=search_type,
                )

                paused_scan_context = {
                    "domain": domain,
                    "engines": engines[engines.index(engine_name):] if engine_name in engines else engines,
                    "devices": devices,
                    "location": location,
                    "language": language,
                    "keywords": remaining_kws,
                    "search_type": search_type,
                    "limit": limit,
                    "blocked_keyword": tracker.blocked_keyword,
                    "blocked_url": blocked_url,
                    "engine_name": engine_name,
                    "device": device
                }

                current_scan_status["is_scanning"] = False
                current_scan_status["paused_for_captcha"] = True
                current_scan_status["blocked_keyword"] = tracker.blocked_keyword
                current_scan_status["blocked_url"] = blocked_url
                novnc_url = _configured_novnc_url() if is_server_mode() else ""
                current_scan_status["novnc_url"] = novnc_url
                current_scan_status["browser_mode"] = BROWSER_MODE
                current_scan_status["phase_title"] = f"⛔ CAPTCHA Engeli: '{tracker.blocked_keyword}'"

                await broadcast_ws({
                    "type": "captcha_paused",
                    "keyword": tracker.blocked_keyword,
                    "blocked_url": blocked_url,
                    "novnc_url": novnc_url,
                    "browser_mode": BROWSER_MODE,
                    "remaining_count": len(remaining_kws),
                    "status": current_scan_status
                })
                is_scanning = False
                return {"outcome": "needs_verification", "error": "CAPTCHA doğrulaması gerekli"}

            scan_errors.extend(r.title for r in results if getattr(r,'title',None) and
                               (r.title.startswith('Hata:') or r.title.startswith('⛔')))
            if results:
                storage.save_run_results(
                    domain=domain,
                    engine_name=engine_name,
                    device=device,
                    location=location,
                    language=language,
                    results=results,
                    max_rank=limit,
                    search_type=search_type
                )

            if window_closed:
                remaining = keywords[len(results):]
                pending = ([dict(engine=engine_name,device=device,keywords=remaining)] if remaining else []) + phases[combo_idx:]
                if pending:
                    return {"outcome": "paused_window", "remaining_keywords": pending[0]['keywords'],
                            "resume_context":dict(engine=pending[0]['engine'],device=pending[0]['device'],
                                location=location,language=language,phases=pending)}
            if stop_requested:
                break

        existing_keywords = storage.get_keywords(domain)
        combined_keywords = list(existing_keywords)
        seen_kw_lower = {k.lower() for k in existing_keywords}
        for kw in keywords:
            if kw.strip() and kw.strip().lower() not in seen_kw_lower:
                combined_keywords.append(kw.strip())
                seen_kw_lower.add(kw.strip().lower())
        storage.save_keywords(domain, combined_keywords)

        is_stopped = stop_requested
        await broadcast_ws({
            "type": "complete" if not is_stopped else "stopped",
            "domain": domain,
            "engines": engines,
            "devices": devices,
            "was_stopped": is_stopped
        })
        if scan_errors and not is_stopped:
            return {"outcome":"failed","error":"; ".join(scan_errors[:3])}
        return {"outcome": "stopped" if is_stopped else "completed"}
    except Exception as e:
        print(f"[Scan Error] {domain}: {e}")
        return {"outcome": "failed", "error": str(e)}
    finally:
        is_scanning = False
        stop_requested = False
        current_scan_status["is_scanning"] = False
        current_scan_status["scan_state"] = "idle"

async def google_captcha_resolve_and_resume_handler(request):
    """Kullanıcı CAPTCHA'yı çözdükten sonra taramayı kaldığı yerden devam ettirir."""
    global paused_scan_context, current_scan_status, is_scanning

    from seo_rank_tracker.google_session import GoogleSessionChecker
    from seo_rank_tracker.captcha_notifier import send_resolved_alert
    verify_url = (paused_scan_context or {}).get("blocked_url")
    if not await GoogleSessionChecker().is_healthy(force_check=True, test_url=verify_url):
        return web.json_response({'success': False, 'resumed': False, 'error': 'Google oturumu hâlâ CAPTCHA doğrulaması bekliyor. Lütfen Doğrulama Ekranını Aç ile doğrulayıp pencereyi kapattıktan sonra tekrar deneyin.'}, status=409)
    send_resolved_alert()

    ctx = paused_scan_context
    paused_scan_context = None

    if ctx:
        current_scan_status["paused_for_captcha"] = False
        current_scan_status["blocked_keyword"] = None
        await broadcast_ws({
            "type": "resumed",
            "message": f"CAPTCHA aşıldı! '{ctx['domain']}' taraması kaldığı yerden devam ediyor...",
            "status": current_scan_status
        })
        asyncio.create_task(execute_scan_background(
            domain=ctx["domain"],
            engines=ctx["engines"],
            devices=ctx["devices"],
            location=ctx["location"],
            language=ctx["language"],
            keywords=ctx["keywords"],
            search_type=ctx["search_type"],
            limit=ctx["limit"]
        ))
        return web.json_response({
            "success": True,
            "resumed": True,
            "message": f"CAPTCHA çözüldü! '{ctx['domain']}' için kalan {len(ctx['keywords'])} anahtar kelime taranıyor..."
        })
    else:
        return web.json_response({
            "success": True,
            "resumed": False,
            "message": "Google CAPTCHA oturumu başarıyla yenilendi."
        })

# ── Scheduler Worker ─────────────────────────────────────────────────────────

async def scheduler_tick(now=None):
    global is_background_scheduled_scan
    now = now or datetime.now(UTC)
    if is_scanning or paused_scan_context:
        return
    for saved in storage.get_all_schedules():
        domain = saved.get('domain')
        if not domain or not saved.get('enabled'):
            continue
        try:
            sched = storage.prepare_schedule(domain, now=now)
            keywords = sched.get('remaining_keywords') or storage.get_keywords(domain)
            token = storage.claim_schedule(domain,sched.get('next_run'),now=now)
            if not token:
                continue
            result = {'outcome':'interrupted','error':'Zamanlayıcı iptal edildi'}
            try:
                is_background_scheduled_scan = True
                if not keywords:
                    result = {'outcome':'skipped','error':'Anahtar kelime yok'}
                else:
                    phase = sched.get('resume_context') or sched
                    result = await execute_scan_background(domain,phase['engine'],phase['device'],
                        phase['location'],phase['language'],keywords,scheduled_settings=sched,
                        resume_context=sched.get('resume_context'),
                        on_started=lambda: storage.mark_schedule_started(domain,token))
                    if not isinstance(result,dict):
                        result = {'outcome':'failed','error':'Tarama sonucu bildirilmedi'}
            except Exception as e:
                result = {'outcome':'failed','error':str(e)}
            finally:
                is_background_scheduled_scan = False
                storage.finish_schedule(domain,token,result,now=datetime.now(UTC))
            break
        except Exception as e:
            print(f'[Scheduler Error] {domain}: {e}')

async def system_info_handler(request):
    return web.json_response({
        "browser_mode": BROWSER_MODE,
        "scheduler_active": _scheduler_enabled(),
        "legacy_host_bridges_enabled": _legacy_host_bridges_enabled(),
        "novnc_url": _configured_novnc_url() if is_server_mode() else "",
    })


async def standalone_google_captcha_status_handler(request):
    from seo_rank_tracker.google_session import GoogleSessionChecker
    checker = GoogleSessionChecker()
    st = checker._state
    return web.json_response({
        "blocked": st.get("blocked", False),
        "last_error": st.get("last_error"),
        "blocked_at": st.get("blocked_at"),
        "resolved_at": st.get("resolved_at"),
        "last_check": st.get("last_check"),
        "browser_mode": BROWSER_MODE,
        "novnc_url": _configured_novnc_url() if is_server_mode() else "",
    })


async def standalone_google_captcha_resolve_handler(request):
    from seo_rank_tracker.google_session import GoogleSessionChecker
    from seo_rank_tracker.captcha_notifier import send_resolved_alert
    if not await GoogleSessionChecker().is_healthy(force_check=True):
        return web.json_response(
            {"success": False, "error": "Google oturumu hâlâ engelli veya doğrulanamadı."},
            status=409,
        )
    send_resolved_alert()
    return web.json_response({"success": True, "message": "Google oturumu sağlıklı olarak işaretlendi."})


def _launch_local_captcha_browser(url: str = "https://www.google.com/search?q=seo&hl=tr&gl=tr") -> bool:
    """Embedded/yerel masaüstü kurulumda persistent SEO profiliyle görünür Chromium açar."""
    import subprocess
    os.makedirs(_SEO_RUNTIME.profile, exist_ok=True)
    code = (
        "import asyncio\n"
        "from playwright.async_api import async_playwright\n"
        "async def _run():\n"
        "    async with async_playwright() as p:\n"
        f"        ctx = await p.chromium.launch_persistent_context({_SEO_RUNTIME.profile!r}, headless=False, args=['--disable-blink-features=AutomationControlled'])\n"
        "        page = ctx.pages[0] if ctx.pages else await ctx.new_page()\n"
        f"        await page.goto({url!r})\n"
        "        try:\n"
        "            await page.wait_for_event('close', timeout=300000)\n"
        "        except Exception:\n"
        "            pass\n"
        "        await ctx.close()\n"
        "asyncio.run(_run())\n"
    )
    subprocess.Popen([sys.executable, "-c", code])
    return True


async def standalone_google_captcha_launch_handler(request):
    target_url = (paused_scan_context or {}).get("blocked_url") or current_scan_status.get("blocked_url") or "https://www.google.com/search?q=seo&hl=tr&gl=tr"
    if is_server_mode():
        from seo_rank_tracker.cdp_browser import ensure_cdp_chrome
        try:
            ok = await asyncio.to_thread(ensure_cdp_chrome, target_url, True)
            if not ok:
                return web.json_response(
                    {"success": False, "error": "SEO CDP tarayıcısı başlatılamadı."},
                    status=503,
                )
            return web.json_response({
                "success": True,
                "mode": "server",
                "message": "Sunucu SEO tarayıcısı hazır.",
                "novnc_url": _configured_novnc_url(),
            })
        except Exception as exc:
            return web.json_response({"success": False, "error": str(exc)}, status=503)

    # Embedded / yerel mod: görünür yerel Chromium penceresi aç (GUI yoksa açık hata dön)
    if os.name != "nt" and sys.platform != "darwin" and not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
        return web.json_response({
            "success": False,
            "mode": "embedded",
            "error": "Headless VPS ortamında grafik ekran (DISPLAY) yok. Sıfır CAPTCHA için Ayarlar → Google Custom Search API Havuzu veya alternatif motor (DuckDuckGo/Yandex) kullanın.",
        }, status=400)

    try:
        await asyncio.to_thread(_launch_local_captcha_browser, target_url)
        return web.json_response({
            "success": True,
            "mode": "embedded",
            "url": target_url,
            "message": "Yerel Chromium doğrulama penceresi açıldı. CAPTCHA'yı çözüp tarayıcıyı kapattıktan sonra 'Çözdüm, Taramayı Devam Ettir' butonuna tıklayın.",
        })
    except Exception as exc:
        return web.json_response({"success": False, "error": f"Yerel tarayıcı açılamadı: {exc}"}, status=500)


async def scheduler_worker(app):
    if not _scheduler_enabled():
        print("⏰ [Scheduler] SEO_ENABLE_SCHEDULER=0 nedeniyle zamanlayıcı kapalı.")
        return
    print("⏰ [Scheduler] Arka plan zamanlayıcı aktif (kontrol aralığı: 60 sn).")
    while True:
        try:
            await scheduler_tick()
        except asyncio.CancelledError:
            break
        except Exception as e:
            print(f"[Scheduler Worker Error] {e}")
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            break

async def start_background_tasks(app):
    if _scheduler_enabled():
        app["scheduler_task"] = asyncio.create_task(scheduler_worker(app))
    if _legacy_host_bridges_enabled():
        from seo_rank_tracker.proxies_and_tools import ensure_filebrowser, ensure_growth_agent
        ensure_filebrowser()
        ensure_growth_agent()
        async def _legacy_watchdog():
            while True:
                try:
                    ensure_filebrowser()
                    ensure_growth_agent()
                except Exception as e:
                    print(f"[ServiceWatchdog] Error: {e}")
                await asyncio.sleep(25)
        app["watchdog_task"] = asyncio.create_task(_legacy_watchdog())

async def cleanup_background_tasks(app):
    for key in ("watchdog_task", "scheduler_task"):
        task = app.get(key)
        if task:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

# ── App Factory & Entrypoint ─────────────────────────────────────────────────

def create_app():
    app = web.Application(client_max_size=1024**3)
    app[STORAGE_KEY] = storage

    # 1. Core SEO Routes
    app.router.add_get("/", index_handler)
    app.router.add_get("/ws/scan", websocket_handler)
    app.router.add_get("/api/system/info", system_info_handler)
    app.router.add_get("/api/domains", list_domains_handler)
    app.router.add_post("/api/projects", create_project_handler)
    app.router.add_delete("/api/projects/{domain}", delete_project_handler)
    app.router.add_get("/api/scan/status", scan_status_handler)
    app.router.add_post("/api/scan/stop", scan_stop_handler)
    app.router.add_get("/api/rankings/{domain}", get_rankings_handler)
    app.router.add_get("/api/history/{domain}", list_history_handler)
    app.router.add_get("/api/history/{domain}/{filename}", get_history_file_handler)
    app.router.add_delete("/api/history/{domain}/{filename}", delete_history_file_handler)
    app.router.add_post("/api/scan/clear", clear_scan_logs_handler)
    app.router.add_get("/api/keywords/{domain}", get_keywords_handler)
    app.router.add_post("/api/keywords/{domain}", save_keywords_handler)
    app.router.add_get("/api/keywords/{domain}/excluded", get_excluded_keywords_handler)
    app.router.add_post("/api/keywords/{domain}/excluded", save_excluded_keywords_handler)
    app.router.add_get("/api/schedule/{domain}", get_schedule_handler)
    app.router.add_post("/api/schedule/{domain}", save_schedule_handler)
    app.router.add_get("/api/schedules", list_schedules_handler)
    app.router.add_get("/api/download/{domain}/csv", download_csv_handler)
    app.router.add_get("/api/download/{domain}/md", download_md_handler)
    app.router.add_post("/api/scan", scan_handler)
    app.router.add_post("/api/google/captcha-resolve-and-resume", google_captcha_resolve_and_resume_handler)

    # 2. IndexNow & Backlinks
    setup_indexnow_backlinks(app)

    # 3. Vault & Multi-Source Keyword Discovery
    setup_vault_and_discovery(app)

    # 4. Standalone Google CAPTCHA Routes (veya opsiyonel eski sunucu köprüleri)
    if _legacy_host_bridges_enabled():
        from seo_rank_tracker.proxies_and_tools import setup_proxies_and_tools
        from seo_rank_tracker.host_bridges import setup_host_bridges
        setup_proxies_and_tools(app)
        setup_host_bridges(app)
    else:
        app.router.add_get("/api/google/captcha-status", standalone_google_captcha_status_handler)
        app.router.add_post("/api/google/captcha-resolve", standalone_google_captcha_resolve_handler)
        app.router.add_post("/api/google/captcha-launch", standalone_google_captcha_launch_handler)

    app.on_startup.append(start_background_tasks)
    app.on_cleanup.append(cleanup_background_tasks)
    return app

if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    print(f"🚀 SEO Rank Tracker Dashboard başlatılıyor: http://0.0.0.0:{port}")
    web.run_app(create_app(), host="0.0.0.0", port=port)
