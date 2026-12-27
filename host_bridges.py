"""
Host IPC and Automation Bridges for Marka Motoru, Sinematik Studio, Canva, and Google Vids.
Listens on Port 8080.
Includes FIFO execution lock and BrokenPipe-safe logging for Google Vids.
"""

import os
import sys
import json
import re
import hmac
import time
import glob
import shutil
import asyncio
import subprocess
import collections
from datetime import datetime
from typing import Optional, Dict, List, Any
import aiohttp
from aiohttp import web, WSMsgType

VIDS_LOG_FILE = "/opt/data/logs/google_vids_bridge.log"
_vids_lock = asyncio.Lock()

def vids_bridge_log(msg: str):
    """Safely append logs to disk without relying on fragile terminal pipes."""
    try:
        os.makedirs(os.path.dirname(VIDS_LOG_FILE), exist_ok=True)
        with open(VIDS_LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
    except Exception:
        pass

# ── VNC WebSocket Bridge (:5901/:5902/:5903) ──────────────────────────────────

async def vnc_websocket_bridge_handler(request):
    """noVNC'den gelen WebSocket bağlantısını localhost x11vnc 5901 portuna köprüler."""
    ws = web.WebSocketResponse(protocols=['binary'])
    await ws.prepare(request)

    target_host = "127.0.0.1"
    service = request.query.get('service')
    ports_map = {'tiktok': 5903, 'seo': 5902, 'canva': 5901}
    reader, writer = None, None

    if service in ports_map:
        candidate_ports = [ports_map[service]]
    else:
        candidate_ports = [5903, 5901, 5902]

    connected_port = None
    for p in candidate_ports:
        try:
            reader, writer = await asyncio.wait_for(asyncio.open_connection(target_host, p), timeout=1.5)
            connected_port = p
            break
        except Exception:
            continue

    if not reader or not writer:
        try:
            print(f"[VNC Bridge] ❌ Hicbir VNC portuna ({candidate_ports}) baglanilamadi!", file=sys.stderr)
        except (BrokenPipeError, OSError):
            pass
        await ws.close()
        return ws

    try:
        print(f"[VNC Bridge] ✅ Port {connected_port} uzerinden VNC baglantisi kuruldu!")
    except (BrokenPipeError, OSError):
        pass

    async def ws_to_tcp():
        try:
            async for msg in ws:
                if msg.type == WSMsgType.BINARY:
                    writer.write(msg.data)
                    await writer.drain()
                elif msg.type in (WSMsgType.CLOSE, WSMsgType.CLOSED, WSMsgType.ERROR):
                    break
        except Exception:
            pass
        finally:
            writer.close()

    async def tcp_to_ws():
        try:
            while True:
                data = await reader.read(65536)
                if not data:
                    break
                await ws.send_bytes(data)
        except Exception:
            pass
        finally:
            await ws.close()

    await asyncio.gather(ws_to_tcp(), tcp_to_ws(), return_exceptions=True)
    return ws

# ── Google Captcha Gate Handlers ──────────────────────────────────────────────

async def google_captcha_status_handler(request):
    """Google oturum durumunu döner."""
    STATE_FILE = "/tmp/google_session_state.json"
    state = {"blocked": False, "last_check": 0, "last_error": None}
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE) as f:
                state = json.load(f)
        except Exception:
            pass
    return web.json_response({
        "blocked": state.get("blocked", False),
        "last_error": state.get("last_error"),
        "blocked_at": state.get("blocked_at"),
        "resolved_at": state.get("resolved_at"),
        "last_check": state.get("last_check"),
    })

async def google_captcha_resolve_handler(request):
    """Kullanıcı CAPTCHA'yı çözdükten sonra durumu sıfırlar."""
    from seo_rank_tracker.google_session import GoogleSessionChecker
    if not await GoogleSessionChecker().is_healthy(force_check=True):
        return web.json_response({'success': False, 'error': 'Google session still blocked or unverified'}, status=409)
    try:
        if "/opt/data" not in sys.path:
            sys.path.insert(0, "/opt/data")
        from seo_rank_tracker.captcha_notifier import send_resolved_alert
        send_resolved_alert()
    except Exception:
        pass
    return web.json_response({"success": True, "message": "Google oturumu sağlıklı olarak işaretlendi."})

async def google_captcha_launch_handler(request):
    """noVNC ekranında Chromium'u chrome_profile_seo ile açar."""
    from seo_rank_tracker.cdp_browser import ensure_cdp_chrome
    try:
        ok = await asyncio.to_thread(ensure_cdp_chrome, 'https://www.google.com', True)
        if not ok:
            return web.json_response({'success': False, 'error': 'SEO browser unavailable or port owned by another session'}, status=503)
        return web.json_response({
            'success': True,
            'message': 'Isolated SEO session ready for manual action.',
            'novnc_url': 'http://43.131.47.253:8080/novnc/vnc_auto.html?path=novnc/websockify%3Fservice%3Dseo'
        })
    except Exception as exc:
        return web.json_response({'success': False, 'error': str(exc)}, status=503)

# ── Canva Automation Bridges ──────────────────────────────────────────────────

async def canva_browser_launch_handler(request):
    """noVNC ekranında Chromium'u chrome_profile_canva ile açar."""
    sys.path.insert(0, '/opt/data/scripts')
    from browser_lifecycle import CANVA
    try:
        ok = await asyncio.to_thread(CANVA.start, 'https://www.canva.com/login', True)
        if not ok:
            return web.json_response({'success': False, 'error': 'Canva tarayıcısı başlatılamadı'}, status=503)
        CANVA.schedule_idle_cleanup(900)
        return web.json_response({
            'success': True,
            'message': 'Canva noVNC oturumu hazır.',
            'novnc_url': 'http://43.131.47.253:8080/novnc/vnc_auto.html?path=novnc/websockify%3Fservice%3Dcanva'
        })
    except Exception as exc:
        return web.json_response({'success': False, 'error': str(exc)}, status=500)

async def canva_export_bridge_handler(request):
    """Canva Connect API export-design çağrısını canva_cli.py üzerinden 1.5s'de çalıştırıp taze S3 indirme URL'lerini döner."""
    try:
        body = await request.json()
        design_id = body.get("design_id")
        if not design_id:
            return web.json_response({"ok": False, "error": "design_id zorunludur"}, status=400)

        format_spec = body.get("format", {"type": "png"})
        if not isinstance(format_spec, dict):
            format_spec = {"type": "png"}

        args = {"design_id": design_id, "format": format_spec}
        if "pages" in body and isinstance(body["pages"], list):
            args["format"]["pages"] = body["pages"]
        if "token_json" in body and body["token_json"]:
            args["token_json"] = body["token_json"]
        if "no_fallback" in body:
            args["no_fallback"] = bool(body["no_fallback"])

        import subprocess
        cli_py = "/opt/hermes/.venv/bin/python"
        script_path = "/opt/data/canva_cli.py"

        def run_cli():
            cmd = [cli_py, script_path, "export-design", json.dumps(args)]
            return subprocess.run(cmd, capture_output=True, text=True, timeout=90)

        res = await asyncio.to_thread(run_cli)
        if res.returncode != 0:
            return web.json_response({"ok": False, "error": f"CLI hatası: {res.stderr or res.stdout}"}, status=500)

        parsed = json.loads(res.stdout)
        if parsed.get("is_error"):
            code = parsed.get("code") or "api_error"
            err_msg = parsed.get("error") or parsed.get("content") or "Canva API hatası"
            return web.json_response({
                "ok": False,
                "error": err_msg,
                "code": code
            }, status=429 if code == "quota_exceeded" else 500)

        urls = []
        for block in parsed.get("content", []):
            if isinstance(block, dict):
                job = block.get("job", {})
                if "urls" in job and isinstance(job["urls"], list):
                    urls = job["urls"]
                    break
                elif "urls" in block and isinstance(block["urls"], list):
                    urls = block["urls"]
                    break

        if not urls:
            return web.json_response({"ok": False, "error": "Export URL'leri bulunamadı", "raw": parsed}, status=500)

        return web.json_response({
            "ok": True,
            "urls": urls,
            "page_count": len(urls)
        })
    except Exception as exc:
        return web.json_response({"ok": False, "error": str(exc)}, status=500)

async def canva_export_video_bridge_handler(request):
    """Canva Connect API export-design format mp4 çağrısını canva_cli.py üzerinden çalıştırıp MP4 URL döner."""
    try:
        body = await request.json()
        design_id = body.get("design_id")
        if not design_id:
            return web.json_response({"ok": False, "error": "design_id zorunludur"}, status=400)

        quality = body.get("quality", "horizontal_1080p")
        format_spec = {"type": "mp4", "quality": quality}
        args = {"design_id": design_id, "format": format_spec}

        import subprocess
        cli_py = "/opt/hermes/.venv/bin/python"
        script_path = "/opt/data/canva_cli.py"

        def run_cli():
            cmd = [cli_py, script_path, "export-design", json.dumps(args)]
            return subprocess.run(cmd, capture_output=True, text=True, timeout=120)

        res = await asyncio.to_thread(run_cli)
        if res.returncode != 0:
            return web.json_response({"ok": False, "error": f"CLI hatası: {res.stderr or res.stdout}"}, status=500)

        parsed = json.loads(res.stdout)
        if parsed.get("is_error"):
            return web.json_response({"ok": False, "error": parsed.get("content") or "Canva API hatası"}, status=500)

        download_url = None
        for block in parsed.get("content", []):
            if isinstance(block, dict):
                job = block.get("job", {})
                urls = job.get("urls") or block.get("urls")
                if isinstance(urls, list) and len(urls) > 0:
                    download_url = urls[0]
                    break

        if not download_url:
            return web.json_response({"ok": False, "error": "MP4 indirme bağlantısı alınamadı", "raw": parsed}, status=500)

        return web.json_response({
            "ok": True,
            "download_url": download_url
        })
    except Exception as exc:
        return web.json_response({"ok": False, "error": str(exc)}, status=500)

# ── Google Vids Runner Bridge (FIFO Lock & Safe Logging) ──────────────────────

async def google_vids_browser_accounts_handler(request):
    try:
        import urllib.request as _urllib, re as _re
        accounts = []
        ls_path = "/opt/data/chrome_profile_canva/Local State"
        if os.path.exists(ls_path):
            try:
                with open(ls_path) as f:
                    ls = json.load(f)
                cache = ls.get("profile", {}).get("info_cache", {})
                for prof_dir, pdata in cache.items():
                    u_name = pdata.get("user_name", "")
                    if u_name and "@gmail.com" in u_name:
                        accounts.append({
                            "email": u_name,
                            "displayName": pdata.get("name") or u_name.split("@")[0],
                            "authuserIndex": 0,
                            "profileDirectory": prof_dir
                        })
            except Exception:
                pass

        try:
            # ListAccounts, 9222'de ŞU AN çalışan profilin oturumlarını döndürür;
            # bulunan hesaplar o profile aittir (eskiden sabit "Profile 1" yazılıyordu).
            running_profile = "Default"
            try:
                _ps = subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True, timeout=3).stdout
                for _ln in _ps.splitlines():
                    if "remote-debugging-port=9222" in _ln:
                        _m = _re.search(r"--profile-directory=(.+?)(?:\s--|$)", _ln)
                        if _m:
                            running_profile = _m.group(1).strip()
                        break
            except Exception:
                pass
            with _urllib.urlopen("http://127.0.0.1:9222/json/list", timeout=3) as r:
                tabs = json.load(r)
            target_tab = next((t for t in tabs if "google.com" in t.get("url", "") and t.get("webSocketDebuggerUrl")), None)
            if not target_tab:
                target_tab = next((t for t in tabs if t.get("type") == "page" and t.get("webSocketDebuggerUrl")), None)
            if target_tab:
                ws_url = target_tab["webSocketDebuggerUrl"]
                async with aiohttp.ClientSession() as session:
                    async with session.ws_connect(ws_url) as ws:
                        expr = "(async () => { const r = await fetch('https://accounts.google.com/ListAccounts?source=ogb', { credentials: 'include' }); return await r.text(); })()"
                        await ws.send_json({"id": 1, "method": "Runtime.evaluate", "params": {"expression": expr, "awaitPromise": True, "returnByValue": True}})
                        msg = await ws.receive_json()
                        html = msg.get("result", {}).get("result", {}).get("value", "")
                        raw_emails = _re.findall(r'(?:\\x22|\")([a-zA-Z0-9._%+-]+@gmail\.com)', html)
                        emails = list(dict.fromkeys(raw_emails))
                        for idx, email in enumerate(emails):
                            existing = next((a for a in accounts if a["email"].lower() == email.lower()), None)
                            if existing:
                                # İndeks yalnızca hesap çalışan profile aitse geçerlidir
                                if existing.get("profileDirectory") == running_profile:
                                    existing["authuserIndex"] = idx
                            else:
                                accounts.append({
                                    "email": email,
                                    "displayName": email.split("@")[0],
                                    "authuserIndex": idx,
                                    "profileDirectory": running_profile
                                })
        except Exception:
            pass

        return web.json_response({"ok": True, "accounts": accounts})
    except Exception as exc:
        return web.json_response({"ok": False, "error": str(exc)}, status=500)

async def google_vids_run_bridge_handler(request: web.Request) -> web.Response:
    """Direct host runner for Google Vids automation.
    Sequential execution protected by asyncio.Lock to avoid browser collisions in batch mode.
    BrokenPipe-safe logging directly to file."""
    import urllib.request

    try:
        body = await request.json()
        job_id = body.get("job_id")
        if not job_id:
            return web.json_response({"ok": False, "error": "job_id is required"}, status=400)

        title = body.get("title", "Google Vids Video")
        aspect_ratio = body.get("aspect_ratio", "9:16")
        music_prompt = body.get("music_prompt", "")
        narrative_mode = body.get("narrative_mode", "hybrid")
        authuser = int(body.get("authuser", 1))
        profile_dir = body.get("profile_dir", "Default")
        scenes = body.get("scenes", [])
        reference_image = body.get("reference_image") or body.get("reference_image_url") or ""
        callback_url = body.get("callback_url", "")
        callback_token = body.get("callback_token", "")
        force_new = bool(body.get("force_new", False))
        remove_watermark = bool(body.get("remove_watermark", True))

        async def _execute_vids_automation():
            callback_base = callback_url.rsplit("/api/", 1)[0] if "/api/" in callback_url else "http://10.0.1.1:3100"
            progress_url = f"{callback_base}/api/internal/google-vids/jobs/{job_id}/progress"
            fail_url = f"{callback_base}/api/internal/google-vids/jobs/{job_id}/fail"

            async def report_progress(payload):
                try:
                    headers = {"Content-Type": "application/json"}
                    if callback_token:
                        headers["Authorization"] = f"Bearer {callback_token}"
                    async with aiohttp.ClientSession() as s:
                        await s.post(progress_url, json=payload, headers=headers, timeout=aiohttp.ClientTimeout(total=4))
                except Exception:
                    pass

            async def report_fail(err_msg):
                vids_bridge_log(f"[{job_id[:8]}] FAIL REPORT: {err_msg}")
                try:
                    headers = {"Content-Type": "application/json"}
                    if callback_token:
                        headers["Authorization"] = f"Bearer {callback_token}"
                    async with aiohttp.ClientSession() as s:
                        await s.post(fail_url, json={"error": err_msg}, headers=headers, timeout=aiohttp.ClientTimeout(total=4))
                except Exception:
                    pass

            # Acquire global execution lock to prevent parallel browser collisions
            await report_progress({"phase": "queued", "percent": 5, "detail": "Google Vids tarayıcı kilidi bekleniyor (FIFO)..."})
            async with _vids_lock:
                vids_bridge_log(f"[{job_id[:8]}] Acquired vids_lock for job '{title}' ({len(scenes)} scenes)")

                # 1. Ensure Chrome is running on 9222 with correct profile
                sys.path.insert(0, '/opt/data/scripts')
                try:
                    target_profile = profile_dir or "Default"
                    os.environ['CHROME_PROFILE_DIR'] = target_profile
                    from browser_lifecycle import CANVA
                    from pathlib import Path
                    
                    need_restart = False
                    if CANVA.available():
                        state = CANVA.read()
                        c_pid = state.get("pids", {}).get("chrome", {}).get("pid")
                        if c_pid and Path(f"/proc/{c_pid}/cmdline").exists():
                            cmd_str = Path(f"/proc/{c_pid}/cmdline").read_bytes().decode("utf-8", errors="ignore").replace("\x00", " ")
                            if f"--profile-directory={target_profile}" not in cmd_str:
                                vids_bridge_log(f"[{job_id[:8]}] Profil değişimi tespit edildi ({target_profile}), Chrome yeniden başlatılıyor...")
                                need_restart = True
                    else:
                        need_restart = True

                    if need_restart:
                        if CANVA.available():
                            await asyncio.to_thread(CANVA.stop)
                            await asyncio.sleep(1)
                        await asyncio.to_thread(CANVA.start, f"https://docs.google.com/videos/create?authuser={authuser}", True)
                        await asyncio.sleep(2)
                except Exception as e:
                    vids_bridge_log(f"[{job_id[:8]}] CANVA.start warning: {e}")

                # 2. Write scenes to temp file
                scenes_path = f"/tmp/vids_scenes_{job_id}.json"
                with open(scenes_path, "w", encoding="utf-8") as f:
                    json.dump(scenes, f, ensure_ascii=False, indent=2)

                # 3. Prepare reference images (up to 3 chips: Person, Location, Object)
                chips_dir = f"/tmp/vids_chips_{job_id}"
                os.makedirs(chips_dir, exist_ok=True)

                def _to_slug(val):
                    t = str(val or "ref").lower()
                    for tr_c, en_c in [('ğ','g'),('ü','u'),('ş','s'),('ı','i'),('ö','o'),('ç','c')]:
                        t = t.replace(tr_c, en_c)
                    t = re.sub(r'[^a-z0-9]+', '_', t).strip('_')
                    return t or "ref"

                ref_chips_input = body.get("reference_chips") or []
                resolved_chips = []

                def _download_ref_file(src_url, dest_path):
                    if not src_url:
                        return False
                    fetch_url = src_url
                    if "markamotoru.atolyehanem.com" in fetch_url:
                        fetch_url = fetch_url.replace("https://markamotoru.atolyehanem.com", "http://10.0.1.1:3100")
                    headers = {"User-Agent": "Mozilla/5.0 GoogleVidsBridge/1.0"}
                    if callback_token:
                        headers["Authorization"] = f"Bearer {callback_token}"
                    try:
                        req = urllib.request.Request(fetch_url, headers=headers)
                        with urllib.request.urlopen(req, timeout=15) as resp, open(dest_path, "wb") as out_f:
                            out_f.write(resp.read())
                        return True
                    except Exception:
                        urllib.request.urlretrieve(src_url, dest_path)
                        return True

                def _is_person_target(chip_dict):
                    k = str(chip_dict.get("kind") or "").lower()
                    s = str(chip_dict.get("slug") or chip_dict.get("name") or "").lower()
                    if k == "person":
                        return True
                    return any(p in s for p in ["person", "karakter", "genc_maker", "cocuk", "child", "student", "mentor", "mucit", "usta", "can", "ali", "face", "human"])

                if ref_chips_input and isinstance(ref_chips_input, list):
                    for chip in ref_chips_input[:3]:
                        if _is_person_target(chip):
                            continue
                        slug = _to_slug(chip.get("slug") or chip.get("name") or "ref")
                        fname = chip.get("filename") or f"{slug}.png"
                        if not fname.endswith(".png") and not fname.endswith(".jpg"):
                            fname = f"{slug}.png"
                        loc_path = os.path.join(chips_dir, fname)
                        url = chip.get("url") or ""
                        if url and not os.path.exists(loc_path):
                            try:
                                _download_ref_file(url, loc_path)
                            except Exception as e:
                                vids_bridge_log(f"[{job_id[:8]}] Ref chip download failed ({url}): {e}")
                        if os.path.exists(loc_path):
                            resolved_chips.append({
                                **chip,
                                "localPath": loc_path,
                                "filename": fname,
                                "slug": slug,
                                "tag": chip.get("tag") or f"@{slug}",
                            })

                # Fallback to reference_image_urls if reference_chips not provided (excluding person faces)
                if not resolved_chips:
                    raw_refs = [
                        u for u in (body.get("reference_image_urls") or [])
                        if not any(p in str(u).lower() for p in ["person", "karakter", "genc_maker", "cocuk", "child", "student", "mentor", "mucit", "usta", "can", "ali", "face"])
                    ]
                    if not raw_refs and reference_image and not any(p in str(reference_image).lower() for p in ["person", "karakter", "genc_maker", "cocuk", "child", "student", "mentor", "mucit", "usta", "can", "ali", "face"]):
                        raw_refs = [reference_image]
                    for r_idx, ref_src in enumerate(raw_refs[:3]):
                        fname = f"ref_{r_idx}.png"
                        loc_path = os.path.join(chips_dir, fname)
                        if os.path.exists(ref_src):
                            try:
                                shutil.copyfile(ref_src, loc_path)
                                resolved_chips.append({"localPath": loc_path, "filename": fname, "slug": f"ref_{r_idx}", "tag": f"@ref_{r_idx}"})
                            except Exception as e:
                                vids_bridge_log(f"[{job_id[:8]}] Ref file copy failed ({ref_src}): {e}")
                        elif ref_src.startswith("http"):
                            try:
                                _download_ref_file(ref_src, loc_path)
                                resolved_chips.append({"localPath": loc_path, "filename": fname, "slug": f"ref_{r_idx}", "tag": f"@ref_{r_idx}"})
                            except Exception as e:
                                vids_bridge_log(f"[{job_id[:8]}] Ref image download failed ({ref_src}): {e}")

                ref_img_path = resolved_chips[0]["localPath"] if resolved_chips else ""

                # Populate referenceChips and referenceImages on ALL scenes!
                for sc in scenes:
                    if not sc.get("referenceChips") and resolved_chips:
                        sc["referenceChips"] = resolved_chips
                    if not sc.get("referenceImages") and resolved_chips:
                        sc["referenceImages"] = [c["localPath"] for c in resolved_chips]

                # Re-write scenes with referenceChips populated across all scenes
                with open(scenes_path, "w", encoding="utf-8") as f:
                    json.dump(scenes, f, ensure_ascii=False, indent=2)

                output_mp4 = f"/tmp/vids_out_{job_id}.mp4"

                cmd = [
                    "/opt/hermes/.venv/bin/python",
                    "/opt/data/scripts/google_vids_automation.py",
                    "--job-id", job_id,
                    "--title", title,
                    "--aspect-ratio", aspect_ratio,
                    "--music-prompt", music_prompt,
                    "--narrative-mode", narrative_mode,
                    "--authuser", str(authuser),
                    "--profile-dir", profile_dir,
                    "--scenes-json", scenes_path,
                    "--output-mp4", output_mp4,
                ]
                if ref_img_path and os.path.exists(ref_img_path):
                    cmd.extend(["--reference-image", ref_img_path])
                if force_new:
                    cmd.append("--force-new")
                if remove_watermark:
                    cmd.append("--remove-watermark")

                await report_progress({"phase": "running", "percent": 10, "detail": "Google Vids tarayıcı otomasyonu başlatıldı..."})

                last_stderr_lines = collections.deque(maxlen=30)
                try:
                    env = os.environ.copy()
                    env["DISPLAY"] = ":99"
                    env["LD_LIBRARY_PATH"] = f"/opt/data/lib:{env.get('LD_LIBRARY_PATH', '')}"

                    proc = await asyncio.create_subprocess_exec(
                        *cmd,
                        env=env,
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.PIPE,
                    )

                    last_progress_data = {}
                    async def read_stdout():
                        while True:
                            line = await proc.stdout.readline()
                            if not line:
                                break
                            text = line.decode("utf-8", errors="replace").strip()
                            if text.startswith("__PROGRESS__"):
                                try:
                                    pdata = json.loads(text[len("__PROGRESS__"):])
                                    last_progress_data.update(pdata)
                                    await report_progress(pdata)
                                except Exception:
                                    pass
                            else:
                                if text:
                                    vids_bridge_log(f"[{job_id[:8]}] {text}")
                                    try:
                                        print(f"[VidsRunner:{job_id[:8]}] {text}")
                                    except (BrokenPipeError, OSError):
                                        pass

                    async def read_stderr():
                        while True:
                            line = await proc.stderr.readline()
                            if not line:
                                break
                            text = line.decode("utf-8", errors="replace").strip()
                            if text:
                                last_stderr_lines.append(text)
                                vids_bridge_log(f"[{job_id[:8]}:err] {text}")
                                try:
                                    print(f"[VidsRunner:err:{job_id[:8]}] {text}", file=sys.stderr)
                                except (BrokenPipeError, OSError):
                                    pass

                    await asyncio.gather(read_stdout(), read_stderr())
                    returncode = await proc.wait()
                    vids_bridge_log(f"[{job_id[:8]}] Process finished with exit code {returncode}")

                    if returncode == 0 and os.path.exists(output_mp4) and os.path.getsize(output_mp4) > 1000:
                        native_json_path = f"{output_mp4}.native.json"
                        native_metadata = "{}"
                        if os.path.exists(native_json_path):
                            with open(native_json_path, "r", encoding="utf-8") as f:
                                native_metadata = f.read()

                        google_vids_url = ""
                        try:
                            meta_dict = json.loads(native_metadata)
                            google_vids_url = meta_dict.get("googleVidsUrl") or last_progress_data.get("googleVidsUrl", "")
                        except Exception:
                            google_vids_url = last_progress_data.get("googleVidsUrl", "")

                        # POST multipart to callback_url
                        data = aiohttp.FormData()
                        data.add_field("video", open(output_mp4, "rb"), filename=f"{job_id}.mp4", content_type="video/mp4")
                        data.add_field("nativeMetadata", native_metadata)
                        data.add_field("googleVidsUrl", google_vids_url)

                        headers = {}
                        if callback_token:
                            headers["Authorization"] = f"Bearer {callback_token}"

                        async with aiohttp.ClientSession() as s:
                            async with s.post(callback_url, data=data, headers=headers, timeout=aiohttp.ClientTimeout(total=180)) as resp:
                                if resp.status not in (200, 201):
                                    resp_text = await resp.text()
                                    await report_fail(f"Video callback hatası (HTTP {resp.status}): {resp_text}")
                    else:
                        # Extract informative error from last stderr lines
                        error_detail = ""
                        for err_line in reversed(last_stderr_lines):
                            if "RuntimeError:" in err_line or "Google Vids hatası:" in err_line or "politika uyarısı" in err_line:
                                error_detail = err_line.split("RuntimeError:")[-1].strip()
                                break
                            elif "Exception:" in err_line or "Error:" in err_line:
                                error_detail = err_line.strip()
                                break
                        if not error_detail and last_stderr_lines:
                            error_detail = last_stderr_lines[-1]

                        msg = f"Google Vids otomasyonu başarısız oldu (çıkış kodu {returncode})"
                        if error_detail:
                            msg += f": {error_detail}"
                        await report_fail(msg)

                except Exception as e:
                    vids_bridge_log(f"[{job_id[:8]}] Exception in execution: {e}")
                    await report_fail(f"Google Vids otomasyon hatası: {e}")
                finally:
                    for p in [scenes_path, ref_img_path, output_mp4, f"{output_mp4}.native.json"]:
                        if p and os.path.exists(p):
                            try:
                                os.remove(p)
                            except Exception:
                                pass

        asyncio.create_task(_execute_vids_automation())

        return web.json_response({
            "ok": True,
            "status": "started",
            "job_id": job_id,
            "message": "Google Vids otomasyonu host köprüsünde güvenli kuyruğa alındı."
        })
    except Exception as exc:
        return web.json_response({"ok": False, "error": str(exc)}, status=500)

# ── TikTok Bridges ───────────────────────────────────────────────────────────

async def tiktok_browser_session_bridge_handler(request):
    """TikTok tarayıcı oturumunu kontrol eder (CDP veya profil üzerinden)."""
    import urllib.request as _req, subprocess as _sub
    try:
        with _req.urlopen("http://127.0.0.1:9224/json", timeout=1) as r:
            tabs = json.loads(r.read().decode())
            for t in tabs:
                url = t.get("url", "").lower()
                if "tiktok.com" in url and "login" not in url and "signin" not in url:
                    return web.json_response({"ok": True, "logged_in": True, "method": "cdp_bridge"})
    except Exception:
        pass

    try:
        cmd = [
            "/opt/data/crawl4ai_test/.venv/bin/python",
            "/opt/data/scripts/tiktok_browser_uploader.py",
            "--check-session"
        ]
        proc = _sub.run(cmd, capture_output=True, text=True, timeout=15)
        parsed = json.loads(proc.stdout.strip())
        return web.json_response(parsed)
    except Exception as e:
        return web.json_response({"ok": False, "logged_in": False, "error": str(e)})

async def flow_run_bridge_handler(request):
    """
    Direct Host Runner for Google Flow video scene clips.
    Executes flow_page_driver.py on host and uploads the generated MP4 to callback_url.
    """
    import subprocess as _sub
    try:
        body = await request.json()
        job_id = str(body.get("job_id") or "").strip()
        scene_index = int(body.get("scene_index") or 1)
        prompt = str(body.get("prompt") or "").strip()
        aspect_ratio = str(body.get("aspect_ratio") or "9:16").strip()
        model = str(body.get("model") or "Omni 1.1 Flash").strip()
        callback_url = str(body.get("callback_url") or "").strip()

        if not job_id or not prompt:
            return web.json_response({"ok": False, "error": "job_id and prompt are required"}, status=400)

        out_dir = f"/tmp/flow_scenes_{job_id}"
        os.makedirs(out_dir, exist_ok=True)
        out_mp4 = os.path.join(out_dir, f"scene-{scene_index}.mp4")

        cmd = [
            "/opt/hermes/.venv/bin/python",
            "/opt/data/scripts/flow_page_driver.py",
            "generate",
            "--job-id", job_id,
            "--scene-index", str(scene_index),
            "--prompt", prompt,
            "--aspect-ratio", aspect_ratio,
            "--model", model,
            "--output", out_mp4,
            "--timeout", "360"
        ]

        vids_bridge_log(f"[FlowBridge] Starting scene {scene_index} for job {job_id[:8]}...")
        proc = _sub.run(cmd, capture_output=True, text=True, timeout=380)

        if proc.returncode != 0 or not os.path.exists(out_mp4) or os.path.getsize(out_mp4) < 1000:
            err = proc.stderr or proc.stdout or f"Flow process exited with code {proc.returncode}"
            vids_bridge_log(f"[FlowBridge] Scene {scene_index} failed: {err[-200:]}")
            return web.json_response({"ok": False, "error": err}, status=500)

        # Upload to callback_url if provided
        if callback_url:
            async with aiohttp.ClientSession() as session:
                with open(out_mp4, "rb") as f:
                    form = aiohttp.FormData()
                    form.add_field("sceneIndex", str(scene_index))
                    form.add_field("video", f, filename=f"scene-{scene_index}.mp4", content_type="video/mp4")
                    async with session.post(callback_url, data=form, timeout=60) as resp:
                        cb_text = await resp.text()
                        vids_bridge_log(f"[FlowBridge] Upload callback {resp.status}: {cb_text[:100]}")

        return web.json_response({
            "ok": True,
            "jobId": job_id,
            "sceneIndex": scene_index,
            "clipPath": out_mp4,
            "sizeBytes": os.path.getsize(out_mp4)
        })
    except Exception as e:
        vids_bridge_log(f"[FlowBridge] Error: {e}")
        return web.json_response({"ok": False, "error": str(e)}, status=500)


async def tiktok_browser_upload_bridge_handler(request):
    """TikTok video yüklemesini host üzerindeki Playwright scriptine yönlendirir."""
    import subprocess as _sub, tempfile as _tmp
    try:
        data = await request.post()
        video_field = data.get("video")
        caption = data.get("caption", "")
        visibility = data.get("visibility", "PUBLIC")
        schedule_time = data.get("schedule_time", "")
        is_ai_generated = data.get("is_ai_generated", "true")

        if not video_field:
            return web.json_response({"ok": False, "error": "Video dosyası eksik"}, status=400)

        with _tmp.NamedTemporaryFile("wb", suffix=".mp4", delete=False) as f:
            f.write(video_field.file.read())
            tmp_video_path = f.name

        try:
            cmd = [
                "nice", "-n", "15",
                "/opt/data/crawl4ai_test/.venv/bin/python",
                "/opt/data/scripts/tiktok_browser_uploader.py",
                "--video", tmp_video_path,
                "--caption", str(caption),
                "--visibility", str(visibility)
            ]
            if schedule_time:
                cmd.extend(["--schedule-time", str(schedule_time)])
            if str(is_ai_generated).lower() in ("0", "false", "no", "off"):
                cmd.append("--no-ai-generated")
            else:
                cmd.append("--ai-generated")

            proc = _sub.run(cmd, capture_output=True, text=True, timeout=140)
            res_json = proc.stdout.strip()
            if not res_json:
                return web.json_response({"ok": False, "error": f"Script hatası: {proc.stderr}"}, status=500)
            parsed = json.loads(res_json)
            return web.json_response(parsed)
        finally:
            if os.path.exists(tmp_video_path):
                os.unlink(tmp_video_path)
    except Exception as exc:
        return web.json_response({"ok": False, "error": str(exc)}, status=500)

# ── System Resource Cleanup & Sinematik Studio Manager ─────────────────────────

_BRIDGE_SECRET_FILE = "/opt/data/seo_rank_tracker/.bridge_secret"
_ALLOWED_DISK_TASK_IDS = (
    "uv_cache",
    "npm_cacache",
    "pip_cache",
    "next_cache",
    "chrome_caches",
    "logs_and_scratch",
)

def _get_bridge_secret() -> str:
    env_tok = (os.environ.get("SERVER_MONITOR_BRIDGE_TOKEN") or os.environ.get("SYSTEM_UPDATE_TOKEN") or "").strip()
    if env_tok:
        return env_tok
    try:
        if os.path.exists(_BRIDGE_SECRET_FILE):
            with open(_BRIDGE_SECRET_FILE, "r", encoding="utf-8") as f:
                return f.read().strip()
    except Exception:
        pass
    return ""

def _require_bridge_auth(request: web.Request) -> Optional[web.Response]:
    expected = _get_bridge_secret()
    provided = (request.headers.get("X-Bridge-Token") or "").strip()
    if not expected or not provided or not hmac.compare_digest(provided, expected):
        return web.json_response({"ok": False, "message": "Köprü yetkilendirmesi gerekli."}, status=401)
    return None

def _safe_entry_size(path: str) -> int:
    total = 0
    stack = [path]
    while stack:
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                        elif entry.is_file(follow_symlinks=False):
                            total += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        pass
        except OSError:
            try:
                if os.path.isfile(cur) and not os.path.islink(cur):
                    total += os.path.getsize(cur)
            except OSError:
                pass
    return total

def _get_running_processes() -> List[str]:
    try:
        res = subprocess.run(["ps", "-eo", "comm,args"], capture_output=True, text=True, timeout=3)
        return res.stdout.splitlines()
    except Exception:
        return []

def _is_chrome_profile_active(profile_dir: str, proc_lines: List[str]) -> bool:
    for line in proc_lines:
        parts = line.strip().split(None, 1)
        if not parts:
            continue
        comm = parts[0]
        args = parts[1] if len(parts) > 1 else ""
        if ("chrome" in comm or "chromium" in comm) and profile_dir in args:
            return True
    return False

def _is_next_build_active(proc_lines: List[str]) -> bool:
    for line in proc_lines:
        parts = line.strip().split(None, 1)
        if not parts:
            continue
        comm = parts[0]
        args = parts[1] if len(parts) > 1 else ""
        if comm in ("node", "next-server", "npm") and "next build" in args:
            return True
    return False

def _is_novnc_active(proc_lines: List[str]) -> bool:
    for line in proc_lines:
        parts = line.strip().split(None, 1)
        if not parts:
            continue
        comm = parts[0]
        args = parts[1] if len(parts) > 1 else ""
        if "x11vnc" in comm or "websockify" in comm or "x11vnc" in args:
            return True
    return False

def _find_chrome_cache_dirs(proc_lines: List[str]):
    profiles = [
        "/opt/data/chrome_profile_growth_agent",
        "/opt/data/chrome_profile_canva",
        "/opt/data/chrome_profile_seo",
        "/opt/data/chrome_profile_tiktok",
        "/opt/data/cache/chrome_auto",
        "/opt/data/chrome_profile_dijital.dahi1",
    ]
    targets = []
    skipped = []
    cache_names = {"Cache_Data", "Code Cache", "GPUCache", "DawnCache"}
    for prof in profiles:
        if not os.path.isdir(prof):
            continue
        if _is_chrome_profile_active(prof, proc_lines):
            skipped.append(os.path.basename(prof))
            continue
        for root, dirs, _ in os.walk(prof):
            rel = os.path.relpath(root, prof)
            depth = 0 if rel == "." else rel.count(os.sep) + 1
            if depth >= 3:
                dirs[:] = []
                continue
            matched = [d for d in dirs if d in cache_names]
            for d in matched:
                targets.append(os.path.join(root, d))
            dirs[:] = [d for d in dirs if d not in cache_names]
    return targets, skipped

def _find_logs_and_scratch_targets(proc_lines: List[str]):
    now = time.time()
    targets = []
    for p in glob.glob("/opt/data/logs/*.log.[0-9]*"):
        targets.append(p)
    novnc_log = "/opt/data/logs/novnc_chrome.log"
    if os.path.isfile(novnc_log) and not _is_novnc_active(proc_lines):
        targets.append(novnc_log)
    scratch_root = "/opt/data/cache/scratch"
    if os.path.isdir(scratch_root):
        try:
            with os.scandir(scratch_root) as it:
                for entry in it:
                    try:
                        if now - entry.stat(follow_symlinks=False).st_mtime > 86400:
                            targets.append(entry.path)
                    except OSError:
                        pass
        except OSError:
            pass
    for pat in ("puppeteer_dev_*", "remotion-*", "vids_export_*", "flow_*", "vids_*", "hk_*"):
        for p in glob.glob(os.path.join("/tmp", pat)):
            try:
                if now - os.lstat(p).st_mtime > 3600:
                    targets.append(p)
            except OSError:
                pass
    return targets

def _measure_io_metrics() -> Dict[str, Any]:
    iowait_pct = None
    try:
        def _read_stat():
            with open("/proc/stat", "r", encoding="utf-8") as f:
                fields = [int(x) for x in f.readline().split()[1:9]]
            return sum(fields), fields[4]
        t1, w1 = _read_stat()
        time.sleep(0.15)
        t2, w2 = _read_stat()
        if t2 > t1:
            iowait_pct = round(max(0.0, min(100.0, 100.0 * (w2 - w1) / (t2 - t1))), 1)
    except Exception:
        pass

    psi_some = None
    psi_full = None
    try:
        with open("/proc/pressure/io", "r", encoding="utf-8") as f:
            txt = f.read()
        m_some = re.search(r"some\s+avg10=([0-9.]+)", txt)
        m_full = re.search(r"full\s+avg10=([0-9.]+)", txt)
        if m_some:
            psi_some = float(m_some.group(1))
        if m_full:
            psi_full = float(m_full.group(1))
    except Exception:
        pass

    load1 = None
    try:
        load1 = round(os.getloadavg()[0], 2)
    except Exception:
        pass

    return {
        "iowaitPercent": iowait_pct,
        "ioPsiSomeAvg10": psi_some,
        "ioPsiFullAvg10": psi_full,
        "loadAvg1": load1,
    }

def _collect_disk_report_sync() -> Dict[str, Any]:
    du = shutil.disk_usage("/opt/data")
    used_pct = round((du.used / du.total) * 100.0, 1) if du.total > 0 else 0.0
    io = _measure_io_metrics()
    proc_lines = _get_running_processes()

    uv_bytes = sum(_safe_entry_size(p) for p in ("/opt/data/home/.cache/uv", "/opt/data/cache/uv") if os.path.isdir(p))
    npm_bytes = sum(
        _safe_entry_size(p)
        for p in (
            "/opt/data/home/.npm/_cacache",
            "/opt/data/.npm/_cacache",
            "/opt/data/home/.npm/_logs",
            "/opt/data/.npm/_logs",
        )
        if os.path.exists(p)
    )
    pip_bytes = sum(_safe_entry_size(p) for p in ("/opt/data/home/.cache/pip", "/root/.cache/pip") if os.path.isdir(p))
    next_dir = "/opt/data/yonetici-dashboard/.next/cache"
    next_active = _is_next_build_active(proc_lines)
    next_bytes = _safe_entry_size(next_dir) if os.path.isdir(next_dir) else 0

    chrome_targets, chrome_skipped = _find_chrome_cache_dirs(proc_lines)
    chrome_bytes = sum(_safe_entry_size(p) for p in chrome_targets)

    log_targets = _find_logs_and_scratch_targets(proc_lines)
    log_bytes = sum(_safe_entry_size(p) for p in log_targets)

    tasks = [
        {
            "id": "uv_cache",
            "label": "uv Python Önbelleği",
            "description": "İndirilen uv paket arşivleri (.venv ortamlarına dokunulmaz)",
            "bytes": uv_bytes,
            "skippedNote": None,
        },
        {
            "id": "npm_cacache",
            "label": "npm İndirme Önbelleği",
            "description": "Yalnızca _cacache ve _logs temizlenir (_npx altındaki MCP'ler korunur)",
            "bytes": npm_bytes,
            "skippedNote": None,
        },
        {
            "id": "pip_cache",
            "label": "pip Önbelleği",
            "description": "pip tekerlek/arşiv önbelleği",
            "bytes": pip_bytes,
            "skippedNote": None,
        },
        {
            "id": "next_cache",
            "label": "Next.js Derleme Önbelleği",
            "description": "yonetici-dashboard/.next/cache (build çalışıyorsa atlanır)",
            "bytes": next_bytes,
            "skippedNote": "Aktif build çalıştığı için atlanacak" if next_active else None,
        },
        {
            "id": "chrome_caches",
            "label": "Tarayıcı Önbellekleri",
            "description": "Yalnızca Cache_Data, Code Cache, GPUCache (Cookies ve oturumlar korunur)",
            "bytes": chrome_bytes,
            "skippedNote": f"Aktif atlanacak profil: {', '.join(chrome_skipped)}" if chrome_skipped else None,
        },
        {
            "id": "logs_and_scratch",
            "label": "Eski Loglar, /tmp ve Scratch",
            "description": "Rotasyonlu *.log.N, durağan novnc_chrome.log, >24s scratch ve eski /tmp",
            "bytes": log_bytes,
            "skippedNote": None,
        },
    ]

    return {
        "ok": True,
        "sampledAt": datetime.utcnow().isoformat() + "Z",
        "disk": {
            "mount": "/opt/data",
            "totalBytes": du.total,
            "usedBytes": du.used,
            "availableBytes": du.free,
            "usedPercent": used_pct,
        },
        "io": io,
        "tasks": tasks,
        "reclaimableBytes": sum(t["bytes"] for t in tasks),
    }

def _run_disk_cleanup_sync(task_ids: List[str]) -> Dict[str, Any]:
    before_du = shutil.disk_usage("/opt/data")
    proc_lines = _get_running_processes()
    results = []

    def _rm_path(p: str) -> int:
        sz = _safe_entry_size(p)
        try:
            if os.path.islink(p):
                return 0
            if os.path.isdir(p):
                shutil.rmtree(p, ignore_errors=True)
            elif os.path.exists(p):
                os.unlink(p)
        except Exception:
            pass
        return sz

    for tid in task_ids:
        freed = 0
        note = None
        if tid == "uv_cache":
            for udir in ("/opt/data/home/.cache/uv", "/opt/data/cache/uv"):
                if os.path.isdir(udir):
                    for entry in os.listdir(udir):
                        freed += _rm_path(os.path.join(udir, entry))
        elif tid == "npm_cacache":
            for ndir in ("/opt/data/home/.npm", "/opt/data/.npm"):
                for sub in ("_cacache", "_logs"):
                    p = os.path.join(ndir, sub)
                    if os.path.exists(p):
                        freed += _rm_path(p)
        elif tid == "pip_cache":
            for pdir in ("/opt/data/home/.cache/pip", "/root/.cache/pip"):
                if os.path.isdir(pdir):
                    for entry in os.listdir(pdir):
                        freed += _rm_path(os.path.join(pdir, entry))
        elif tid == "next_cache":
            next_dir = "/opt/data/yonetici-dashboard/.next/cache"
            if _is_next_build_active(proc_lines):
                note = "Aktif build çalıştığı için atlandı"
            elif os.path.isdir(next_dir):
                freed += _rm_path(next_dir)
        elif tid == "chrome_caches":
            targets, skipped = _find_chrome_cache_dirs(proc_lines)
            for p in targets:
                freed += _rm_path(p)
            if skipped:
                note = f"Aktif profil atlandı: {', '.join(skipped)}"
        elif tid == "logs_and_scratch":
            for p in _find_logs_and_scratch_targets(proc_lines):
                freed += _rm_path(p)

        results.append({"id": tid, "estimatedFreedBytes": freed, "note": note})

    after_du = shutil.disk_usage("/opt/data")
    report = _collect_disk_report_sync()
    actual_freed = max(0, after_du.free - before_du.free)
    return {
        "ok": True,
        "cleanedTasks": results,
        "actualFreedBytes": actual_freed,
        "beforeAvailableBytes": before_du.free,
        "afterAvailableBytes": after_du.free,
        "report": report,
    }

async def system_disk_report_handler(request: web.Request) -> web.Response:
    auth_err = _require_bridge_auth(request)
    if auth_err is not None:
        return auth_err
    report = await asyncio.to_thread(_collect_disk_report_sync)
    return web.json_response(report)

async def system_disk_cleanup_handler(request: web.Request) -> web.Response:
    auth_err = _require_bridge_auth(request)
    if auth_err is not None:
        return auth_err
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"ok": False, "message": "Geçersiz JSON gövdesi."}, status=400)
    raw_tasks = body.get("tasks") if isinstance(body, dict) else None
    if not isinstance(raw_tasks, list) or not raw_tasks:
        return web.json_response({"ok": False, "message": "En az bir temizlik görevi seçilmelidir."}, status=400)
    tasks: List[str] = []
    for item in raw_tasks:
        if not isinstance(item, str) or item not in _ALLOWED_DISK_TASK_IDS:
            return web.json_response({"ok": False, "message": f"Geçersiz görev kimliği: {item}"}, status=400)
        if item not in tasks:
            tasks.append(item)
    result = await asyncio.to_thread(_run_disk_cleanup_sync, tasks)
    return web.json_response(result)

async def system_resource_cleanup_handler(request):
    """Host seviyesinde askıda kalan zombi sekmeleri kapatır, bellek ve geçici disk artıklarını temizler."""
    auth_err = _require_bridge_auth(request)
    if auth_err is not None:
        return auth_err
    import urllib.request as _urllib_req, subprocess as _sub, gc as _gc

    closed_tabs = []
    for cdp_port in [9222, 9223, 9224]:
        try:
            req = _urllib_req.Request(f"http://127.0.0.1:{cdp_port}/json/list")
            with _urllib_req.urlopen(req, timeout=2) as r:
                tabs = json.load(r)
                for t in tabs:
                    url = t.get("url", "")
                    title = t.get("title", "")
                    is_stale = (
                        title == "Just a moment..." or
                        "RotateCookiesPage" in url or
                        url == "about:blank" or
                        (url.startswith("data:") and len(url) < 100)
                    )
                    if is_stale:
                        tid = t.get("id")
                        try:
                            close_req = _urllib_req.Request(f"http://127.0.0.1:{cdp_port}/json/close/{tid}")
                            _urllib_req.urlopen(close_req, timeout=2)
                            closed_tabs.append({"port": cdp_port, "title": title[:40], "url": url[:40]})
                        except Exception:
                            pass
        except Exception:
            pass

    try:
        _gc.collect()
        import ctypes
        libc = ctypes.CDLL("libc.so.6")
        libc.malloc_trim(0)
    except Exception:
        pass

    try:
        tmp_clean_cmd = "find /tmp -maxdepth 2 -type d \\( -name 'puppeteer_dev_*' -o -name 'remotion-*' -o -name 'vids_export_*' \\) -mmin +30 -exec rm -rf {} + 2>/dev/null || true"
        _sub.run(tmp_clean_cmd, shell=True, timeout=10)
    except Exception:
        pass

    mem_info = {}
    try:
        res = _sub.run(["free", "-m"], capture_output=True, text=True, timeout=5)
        for line in res.stdout.splitlines():
            if line.startswith("Mem:"):
                parts = line.split()
                mem_info = {
                    "total_mb": int(parts[1]),
                    "used_mb": int(parts[2]),
                    "free_mb": int(parts[3]),
                    "available_mb": int(parts[6]) if len(parts) > 6 else int(parts[3]),
                }
    except Exception:
        pass

    return web.json_response({
        "ok": True,
        "message": f"{len(closed_tabs)} boş tarayıcı sekmesi kapatıldı ve köprü belleği kırpıldı (disk önbellekleri için Disk Temizliği kartını kullanın).",
        "closed_tabs_count": len(closed_tabs),
        "closed_tabs": closed_tabs,
        "memory": mem_info,
    })

async def sinematik_studio_handler(request: web.Request) -> web.Response:
    """Internal On-Demand Manager for Sinematik Video Studio (:5679)"""
    import subprocess as _sub, socket

    action = request.query.get("action", "")
    if not action and request.path.endswith("/start"):
        action = "start"
    elif not action and request.path.endswith("/stop"):
        action = "stop"
    elif not action and request.path.endswith("/status"):
        action = "status"

    if request.method == "POST":
        try:
            body = await request.json()
            action = body.get("action", action)
        except Exception:
            pass

    def is_port_listening(port=5679):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(0.5)
        res = s.connect_ex(('127.0.0.1', port))
        s.close()
        return res == 0

    def get_process_info():
        try:
            res = _sub.run(["pgrep", "-f", "sinematik-studio.*src/index.ts"], capture_output=True, text=True)
            pids = [int(p) for p in res.stdout.split() if p.isdigit()]
            if pids:
                pid = pids[0]
                stat_res = _sub.run(["ps", "-p", str(pid), "-o", "rss,etime,%cpu", "--no-headers"], capture_output=True, text=True)
                parts = stat_res.stdout.split()
                rss_kb = int(parts[0]) if len(parts) > 0 and parts[0].isdigit() else 0
                uptime = parts[1] if len(parts) > 1 else ""
                cpu = parts[2] if len(parts) > 2 else "0.0"
                return {
                    "running": True,
                    "pid": pid,
                    "rss_mb": round(rss_kb / 1024, 1),
                    "uptime": uptime,
                    "cpu_percent": cpu,
                }
        except Exception:
            pass
        return {"running": False, "pid": None, "rss_mb": 0, "uptime": "", "cpu_percent": "0.0"}

    if action == "start":
        pinfo = get_process_info()
        if pinfo["running"] and is_port_listening():
            return web.json_response({
                "ok": True,
                "status": "running",
                "message": "Sinematik Stüdyo zaten çalışıyor.",
                "url": "https://sinematik.43.131.47.253.sslip.io",
                "direct_url": "http://43.131.47.253:5679",
                "process": pinfo
            })

        cmd = "cd /opt/data/sinematik-studio/backend && PORT=5679 nohup ./node_modules/.bin/tsx src/index.ts > /opt/data/sinematik-studio/studio.log 2>&1 &"
        _sub.Popen(cmd, shell=True, start_new_session=True)

        started = False
        for _ in range(12):
            await asyncio.sleep(0.5)
            if is_port_listening():
                started = True
                break

        pinfo = get_process_info()
        return web.json_response({
            "ok": started or pinfo["running"],
            "status": "running" if (started or pinfo["running"]) else "starting",
            "message": "Sinematik Stüdyo başarıyla başlatıldı." if started else "Başlatma komutu iletildi, yükleniyor...",
            "url": "https://sinematik.43.131.47.253.sslip.io",
            "direct_url": "http://43.131.47.253:5679",
            "process": pinfo
        })

    elif action == "stop":
        _sub.run("pkill -9 -f 'sinematik-studio.*src/index.ts' || true", shell=True)
        await asyncio.sleep(0.8)
        listening = is_port_listening()
        return web.json_response({
            "ok": True,
            "status": "stopped" if not listening else "stopping",
            "message": "Sinematik Stüdyo durduruldu. Bellek sunucuya iade edildi."
        })

    else:
        listening = is_port_listening()
        pinfo = get_process_info()
        running = listening or pinfo["running"]
        return web.json_response({
            "ok": True,
            "status": "running" if running else "stopped",
            "url": "https://sinematik.43.131.47.253.sslip.io",
            "direct_url": "http://43.131.47.253:5679",
            "process": pinfo
        })

async def sinematik_merged_videos_handler(request: web.Request) -> web.Response:
    """Returns only completed merged/compiled episode videos from Sinematik Studio."""
    import sqlite3
    db_path = "/opt/data/sinematik-studio/data/huobao.sqlite3"
    if not os.path.exists(db_path):
        return web.json_response({"ok": True, "videos": []})
    
    try:
        con = sqlite3.connect(db_path)
        cur = con.cursor()
        rows = cur.execute('''
            SELECT m.id, m.title, m.merged_url, m.duration, m.created_at, e.episode_number, d.title as drama_title, d.aspect_ratio
            FROM video_merges m
            JOIN episodes e ON m.episode_id = e.id
            JOIN dramas d ON m.drama_id = d.id
            WHERE m.status = 'completed' AND m.merged_url IS NOT NULL
            ORDER BY m.id DESC
        ''').fetchall()
        con.close()

        videos = []
        for r in rows:
            mid, title, merged_url, dur, created_at, ep_num, drama_title, aspect_ratio = r
            abs_path = os.path.join('/opt/data/sinematik-studio/data', merged_url)
            if not os.path.exists(abs_path):
                continue
            
            size_bytes = os.path.getsize(abs_path)
            thumb_path = abs_path.replace('.mp4', '_poster.jpg')
            has_thumb = os.path.exists(thumb_path)
            ar = aspect_ratio or "9:16"

            videos.append({
                "id": f"studio_merge_{mid}",
                "mergeId": mid,
                "name": f"{drama_title} - Bölüm {ep_num} (Tam Kurgu)",
                "title": f"{drama_title} - Bölüm {ep_num} (Tam Kurgu)",
                "dramaTitle": drama_title,
                "episodeNumber": ep_num,
                "durationSeconds": float(dur or 0),
                "aspectRatio": ar,
                "width": 720 if ar == "9:16" else 1280,
                "height": 1280 if ar == "9:16" else 720,
                "sizeBytes": size_bytes,
                "videoRelativePath": merged_url,
                "createdAt": created_at,
                "hasThumb": has_thumb,
                "type": "video",
                "category": "studio"
            })

        return web.json_response({"ok": True, "videos": videos})
    except Exception as e:
        return web.json_response({"ok": False, "error": str(e)}, status=500)

async def sinematik_video_stream_handler(request: web.Request) -> web.StreamResponse:
    """Streams a Sinematik Studio merged video file or serves thumbnail."""
    merge_id_str = request.match_info.get("id", "").replace("studio_merge_", "")
    is_thumb = request.query.get("thumb", "") == "1"

    import sqlite3
    db_path = "/opt/data/sinematik-studio/data/huobao.sqlite3"
    con = sqlite3.connect(db_path)
    cur = con.cursor()
    row = cur.execute('SELECT merged_url FROM video_merges WHERE id=?', (merge_id_str,)).fetchone()
    con.close()

    if not row or not row[0]:
        return web.Response(status=404, text="Video not found")

    abs_path = os.path.join('/opt/data/sinematik-studio/data', row[0])
    if is_thumb:
        thumb_path = abs_path.replace('.mp4', '_poster.jpg')
        if not os.path.exists(thumb_path) and os.path.exists(abs_path):
            try:
                cmd = f'ffmpeg -y -ss 00:00:01 -i "{abs_path}" -vframes 1 -vf "scale=360:-1" "{thumb_path}"'
                os.system(cmd)
            except Exception:
                pass
        if os.path.exists(thumb_path):
            return web.FileResponse(thumb_path)

    if not os.path.exists(abs_path):
        return web.Response(status=404, text="File missing on disk")

    return web.FileResponse(abs_path)

async def novnc_service_handler(request: web.Request) -> web.Response:
    """Internal On-Demand Manager for noVNC / Browser Service (:5901)"""
    import subprocess as _sub

    action = request.query.get("action", "")
    target_url = request.query.get("target_url", "https://accounts.google.com")
    if not action and request.path.endswith("/start"):
        action = "start"
    elif not action and request.path.endswith("/stop"):
        action = "stop"
    elif not action and request.path.endswith("/status"):
        action = "status"

    if request.method == "POST":
        try:
            body = await request.json()
            action = body.get("action", action)
            target_url = body.get("target_url", target_url)
        except Exception:
            pass

    action = action or "status"
    try:
        cmd = ["/opt/data/crawl4ai_test/.venv/bin/python", "/opt/data/scripts/novnc_service_manager.py", action, target_url]
        res = _sub.run(cmd, capture_output=True, text=True, timeout=15)
        parsed = json.loads(res.stdout.strip())
        return web.json_response(parsed)
    except Exception as e:
        return web.json_response({"ok": False, "status": "error", "message": str(e)}, status=500)

async def internal_tts_handler(request: web.Request) -> web.Response:
    """Internal Edge-TTS audio synthesis endpoint for hands-free live voice chat"""
    text = request.query.get("text", "").strip()
    if not text:
        return web.Response(status=400, text="text required")
    voice = request.query.get("voice", "tr-TR-EmelNeural").strip()
    try:
        import edge_tts
        communicate = edge_tts.Communicate(text, voice)
        audio_chunks = []
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_chunks.append(chunk["data"])
        full_audio = b"".join(audio_chunks)
        return web.Response(body=full_audio, content_type="audio/mpeg")
    except Exception as e:
        return web.Response(status=500, text=f"TTS error: {e}")

async def flow_agent_bridge_handler(request: web.Request) -> web.Response:
    """Reverse proxy from host bridge (:8080) to Flow Agent (:8001) with auto-healing."""
    tail = request.match_info.get("tail", "")
    target_url = f"http://127.0.0.1:8001/{tail}"
    if request.query_string:
        target_url += f"?{request.query_string}"
    
    data = await request.read()
    headers = {k: v for k, v in request.headers.items() if k.lower() not in ("host", "content-length")}
    timeout = aiohttp.ClientTimeout(total=400)

    for attempt in range(2):
        try:
            async with aiohttp.ClientSession() as session:
                async with session.request(request.method, target_url, data=data, headers=headers, timeout=timeout) as resp:
                    body = await resp.read()
                    return web.Response(body=body, status=resp.status, content_type=resp.content_type)
        except Exception as e:
            if attempt == 0:
                try:
                    # Event loop'u bloklamamak için thread + timeout (eski hali 8080'i kilitliyordu)
                    await asyncio.to_thread(
                        subprocess.run,
                        ["/bin/bash", "/opt/data/scripts/ensure_flow_runner.sh"],
                        check=False,
                        timeout=15,
                    )
                    await asyncio.sleep(1.5)
                    continue
                except Exception:
                    pass
            return web.json_response({"ok": False, "error": str(e)}, status=502)
    return web.json_response({"ok": False, "error": "flow-agent unavailable"}, status=502)

# ── Router Setup ─────────────────────────────────────────────────────────────

def setup_host_bridges(app: web.Application) -> None:
    """Host köprü ve otomasyon rotalarını aiohttp uygulamasına bağlar."""
    app.router.add_route("*", "/api/internal/flow-agent", flow_agent_bridge_handler)
    app.router.add_route("*", "/api/internal/flow-agent/{tail:.*}", flow_agent_bridge_handler)
    app.router.add_get("/api/internal/tts", internal_tts_handler)
    app.router.add_get("/api/google/captcha-status", google_captcha_status_handler)
    app.router.add_post("/api/google/captcha-resolve", google_captcha_resolve_handler)
    app.router.add_post("/api/google/captcha-launch", google_captcha_launch_handler)

    app.router.add_post("/api/canva/launch", canva_browser_launch_handler)
    app.router.add_post("/api/internal/canva/export", canva_export_bridge_handler)
    app.router.add_post("/api/internal/canva/export-video", canva_export_video_bridge_handler)

    app.router.add_get("/novnc/websockify", vnc_websocket_bridge_handler)
    app.router.add_get("/websockify", vnc_websocket_bridge_handler)

    app.router.add_get("/api/internal/google-vids/browser-accounts", google_vids_browser_accounts_handler)
    app.router.add_post("/api/internal/google-vids/browser-accounts", google_vids_browser_accounts_handler)
    app.router.add_post("/api/internal/google-vids/run", google_vids_run_bridge_handler)
    app.router.add_post("/api/internal/flow/run", flow_run_bridge_handler)

    app.router.add_get("/api/internal/tiktok/session", tiktok_browser_session_bridge_handler)
    app.router.add_post("/api/internal/tiktok/upload", tiktok_browser_upload_bridge_handler)

    app.router.add_post("/api/internal/system/cleanup", system_resource_cleanup_handler)
    app.router.add_get("/api/internal/system/disk-report", system_disk_report_handler)
    app.router.add_post("/api/internal/system/disk-cleanup", system_disk_cleanup_handler)

    app.router.add_get("/api/internal/sinematik-studio", sinematik_studio_handler)
    app.router.add_post("/api/internal/sinematik-studio", sinematik_studio_handler)
    app.router.add_get("/api/internal/sinematik-studio/status", sinematik_studio_handler)
    app.router.add_post("/api/internal/sinematik-studio/start", sinematik_studio_handler)
    app.router.add_post("/api/internal/sinematik-studio/stop", sinematik_studio_handler)
    app.router.add_get("/api/internal/sinematik-studio/videos", sinematik_merged_videos_handler)
    app.router.add_get("/api/internal/sinematik-studio/videos/{id}/stream", sinematik_video_stream_handler)

    app.router.add_get("/api/internal/novnc", novnc_service_handler)
    app.router.add_post("/api/internal/novnc", novnc_service_handler)
    app.router.add_get("/api/internal/novnc/status", novnc_service_handler)
    app.router.add_post("/api/internal/novnc/start", novnc_service_handler)
    app.router.add_post("/api/internal/novnc/stop", novnc_service_handler)

    if os.path.exists("/opt/data/novnc"):
        app.router.add_static("/novnc/", "/opt/data/novnc", show_index=True)
