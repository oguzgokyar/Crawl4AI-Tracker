"""
Reverse Proxies and System Tools for Host Web Service (Port 8080)
Includes FileBrowser, Instagram Growth Agent, Social Media Scraper, and Disk Analyzer.
"""

import os
import socket
import asyncio
import subprocess
import shutil
import aiohttp
from aiohttp import web

DISK_HTML_PATH = os.path.join(os.path.dirname(__file__), "templates", "disk_analyzer.html")

def get_disk_html_content() -> str:
    if os.path.exists(DISK_HTML_PATH):
        with open(DISK_HTML_PATH, "r", encoding="utf-8") as f:
            return f.read()
    return "<h1>Disk Analizör HTML şablonu bulunamadı.</h1>"

# ── FileBrowser Servis Kontrolü ve Proxy Yönlendiricisi ───────────────────────

def ensure_filebrowser():
    """FileBrowser servisinin çalıştığını doğrular, çalışmıyorsa başlatır."""
    s = socket.socket()
    s.settimeout(0.3)
    try:
        s.connect(("127.0.0.1", 8095))
        s.close()
        return
    except Exception:
        pass
    finally:
        s.close()

    print("📁 [FileBrowser] Arka plan servisi başlatılıyor...")
    try:
        log_file = open("/opt/data/filebrowser/filebrowser.log", "a")
        subprocess.Popen(
            ["/opt/data/bin/filebrowser", "-d", "/opt/data/filebrowser/filebrowser.db"],
            stdout=log_file,
            stderr=subprocess.STDOUT
        )
    except Exception as e:
        print(f"📁 [FileBrowser] Başlatma hatası: {e}")

def ensure_growth_agent():
    """Instagram Growth Agent (:8090) servisinin çalıştığını doğrular, çalışmıyorsa başlatır."""
    s = socket.socket()
    s.settimeout(0.3)
    try:
        s.connect(("127.0.0.1", 8090))
        s.close()
        return True
    except Exception:
        pass
    finally:
        s.close()

    print("🤖 [GrowthAgent] Port 8090 servisi başlatılıyor...")
    try:
        log_file = open("/tmp/growth_agent_8090.log", "a")
        subprocess.Popen(
            ["/opt/data/crawl4ai_test/.venv/bin/python", "/opt/data/instagram-growth-agent/server.py", "8090"],
            stdout=log_file,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            cwd="/opt/data/instagram-growth-agent"
        )
        return True
    except Exception as e:
        print(f"🤖 [GrowthAgent] Başlatma hatası: {e}")
        return False

async def filebrowser_proxy_handler(request: web.Request) -> web.StreamResponse:
    ensure_filebrowser()
    target_url = f"http://127.0.0.1:8095{request.rel_url}"
    headers = {k: v for k, v in request.headers.items() if k.lower() not in ["host", "connection"]}

    async with aiohttp.ClientSession() as session:
        try:
            req_kwargs = {
                "method": request.method,
                "url": target_url,
                "headers": headers,
                "allow_redirects": False
            }
            if request.can_read_body:
                req_kwargs["data"] = request.content.iter_chunked(65536)

            async with session.request(**req_kwargs) as resp:
                resp_headers = {
                    k: v for k, v in resp.headers.items()
                    if k.lower() not in ["transfer-encoding", "content-encoding", "connection", "upgrade"]
                }

                # Relax CSP so PDF.js and local canvas can render
                if "content-security-policy" in resp_headers:
                    csp = resp_headers["content-security-policy"]
                    csp = csp.replace("default-src 'self'", "default-src 'self' blob: data: 'unsafe-inline' 'unsafe-eval'")
                    resp_headers["content-security-policy"] = csp

                content_type = resp.headers.get("Content-Type", "")

                # Ensure inline disposition for PDFs so opening in a new tab renders natively
                if "application/pdf" in content_type or request.path.lower().endswith(".pdf"):
                    resp_headers["Content-Disposition"] = "inline"

                # Inject PDF.js multi-page viewer & fullscreen button into FileBrowser HTML
                if "text/html" in content_type and resp.status == 200:
                    html_bytes = await resp.read()
                    html_str = html_bytes.decode("utf-8", errors="replace")
                    inject_code = (
                        '<script src="/pdfjs/pdf.min.js"></script>'
                        '<script src="/pdfjs/filebrowser_pdf_enhancer.js"></script>'
                    )
                    if "</body>" in html_str:
                        html_str = html_str.replace("</body>", f"{inject_code}</body>")
                    else:
                        html_str += inject_code
                    # Remove content-type from headers dict to avoid aiohttp ValueError
                    resp_headers.pop("Content-Type", None)
                    resp_headers.pop("content-type", None)
                    return web.Response(
                        text=html_str,
                        content_type="text/html",
                        charset="utf-8",
                        status=resp.status,
                        headers=resp_headers
                    )

                stream_resp = web.StreamResponse(status=resp.status, headers=resp_headers)
                await stream_resp.prepare(request)
                async for chunk in resp.content.iter_chunked(65536):
                    await stream_resp.write(chunk)
                await stream_resp.write_eof()
                return stream_resp
        except Exception as e:
            return web.Response(status=502, text=f"FileBrowser Proxy Hatası: {e}")

# ── Instagram Growth Agent Proxy (:8090) ──────────────────────────────────────

async def instagram_growth_proxy_handler(request: web.Request) -> web.StreamResponse:
    """Instagram Growth Agent (:8090) ters proxy yönlendiricisi."""
    ensure_growth_agent()
    rel_path = request.match_info.get("tail", "")
    target_url = f"http://127.0.0.1:8090/{rel_path}"
    if request.query_string:
        target_url += f"?{request.query_string}"

    headers = {k: v for k, v in request.headers.items() if k.lower() not in ["host", "connection"]}

    async with aiohttp.ClientSession() as session:
        try:
            req_kwargs = {
                "method": request.method,
                "url": target_url,
                "headers": headers,
                "allow_redirects": False
            }
            if request.can_read_body:
                req_kwargs["data"] = request.content.iter_chunked(65536)

            async with session.request(**req_kwargs) as resp:
                resp_headers = {
                    k: v for k, v in resp.headers.items()
                    if k.lower() not in ["transfer-encoding", "content-encoding", "connection", "upgrade"]
                }
                stream_resp = web.StreamResponse(status=resp.status, headers=resp_headers)
                await stream_resp.prepare(request)
                async for chunk in resp.content.iter_chunked(65536):
                    await stream_resp.write(chunk)
                await stream_resp.write_eof()
                return stream_resp
        except Exception as e:
            return web.Response(status=502, text=f"Instagram Growth Proxy Hatası: {e}")

# ── Sosyal Medya Kazıyıcı Proxy (:8511) ───────────────────────────────────────

async def social_scraper_proxy_handler(request: web.Request) -> web.StreamResponse:
    """Sosyal Medya Kazıyıcı (:8511) ters proxy yönlendiricisi."""
    rel_path = request.match_info.get("tail", "")
    target_url = f"http://127.0.0.1:8511/{rel_path}"
    if request.query_string:
        target_url += f"?{request.query_string}"

    headers = {k: v for k, v in request.headers.items() if k.lower() not in ["host", "connection"]}

    async with aiohttp.ClientSession() as session:
        try:
            req_kwargs = {
                "method": request.method,
                "url": target_url,
                "headers": headers,
                "allow_redirects": False
            }
            if request.can_read_body:
                req_kwargs["data"] = request.content.iter_chunked(65536)

            async with session.request(**req_kwargs) as resp:
                resp_headers = {
                    k: v for k, v in resp.headers.items()
                    if k.lower() not in ["transfer-encoding", "content-encoding", "connection", "upgrade"]
                }
                stream_resp = web.StreamResponse(status=resp.status, headers=resp_headers)
                await stream_resp.prepare(request)
                async for chunk in resp.content.iter_chunked(65536):
                    await stream_resp.write(chunk)
                await stream_resp.write_eof()
                return stream_resp
        except Exception as e:
            return web.Response(status=502, text=f"Sosyal Medya Kazıyıcı Proxy Hatası: {e}")

# ── Meeting Assistant Proxy (:8096) ──────────────────────────────────────────

def ensure_meeting_assistant_server():
    """Google Meet Asistanı servisini kontrol eder, kapalıysa başlatır."""
    s = socket.socket()
    s.settimeout(0.3)
    try:
        s.connect(("127.0.0.1", 8096))
        s.close()
        return
    except Exception:
        pass
    finally:
        s.close()

    print("🚀 [Meeting Assistant] Arka plan servisi başlatılıyor...")
    try:
        subprocess.Popen(
            ["/opt/data/meeting-assistant/run.sh", "start"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
    except Exception as e:
        print(f"⚠️ [Meeting Assistant] Başlatma hatası: {e}")

async def meeting_assistant_proxy_handler(request: web.Request) -> web.StreamResponse:
    """Google Meet Asistanı (:8096) ters proxy yönlendiricisi."""
    if request.path == "/meeting":
        raise web.HTTPFound("/meeting/")

    ensure_meeting_assistant_server()
    rel_path = request.match_info.get("tail", "")
    target_url = f"http://127.0.0.1:8096/{rel_path}"
    if request.query_string:
        target_url += f"?{request.query_string}"

    headers = {k: v for k, v in request.headers.items() if k.lower() not in ["host", "connection"]}

    async with aiohttp.ClientSession() as session:
        try:
            req_kwargs = {
                "method": request.method,
                "url": target_url,
                "headers": headers,
                "allow_redirects": False
            }
            if request.can_read_body:
                req_kwargs["data"] = request.content.iter_chunked(65536)

            async with session.request(**req_kwargs) as resp:
                resp_headers = {
                    k: v for k, v in resp.headers.items()
                    if k.lower() not in ["transfer-encoding", "content-encoding", "connection", "upgrade"]
                }
                stream_resp = web.StreamResponse(status=resp.status, headers=resp_headers)
                await stream_resp.prepare(request)
                async for chunk in resp.content.iter_chunked(65536):
                    await stream_resp.write(chunk)
                await stream_resp.write_eof()
                return stream_resp
        except Exception as e:
            return web.Response(status=502, text=f"Meeting Assistant proxy hatası: {e}")

# ── Growth Library Viewer Proxy (:8092) ──────────────────────────────────────

def ensure_growth_library_server():
    """Growth Library Viewer arka plan servisini kontrol eder, kapalıysa başlatır."""
    s = socket.socket()
    s.settimeout(0.3)
    try:
        s.connect(("127.0.0.1", 8092))
        s.close()
        return
    except Exception:
        pass
    finally:
        s.close()

    print("🚀 [Growth Library] Arka plan servisi başlatılıyor...")
    try:
        subprocess.Popen(
            ["/opt/data/growth-library-viewer/run.sh"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
    except Exception as e:
        print(f"⚠️ [Growth Library] Başlatma hatası: {e}")

async def growth_library_proxy_handler(request: web.Request) -> web.StreamResponse:
    """Instagram Growth Library Viewer (:8092) ters proxy yönlendiricisi."""
    if request.path == "/library":
        raise web.HTTPFound("/library/")

    ensure_growth_library_server()
    rel_path = request.match_info.get("tail", "")
    target_url = f"http://127.0.0.1:8092/{rel_path}"
    if request.query_string:
        target_url += f"?{request.query_string}"

    headers = {k: v for k, v in request.headers.items() if k.lower() not in ["host", "connection"]}

    async with aiohttp.ClientSession() as session:
        try:
            req_kwargs = {
                "method": request.method,
                "url": target_url,
                "headers": headers,
                "allow_redirects": False
            }
            if request.can_read_body:
                req_kwargs["data"] = request.content.iter_chunked(65536)

            async with session.request(**req_kwargs) as resp:
                resp_headers = {
                    k: v for k, v in resp.headers.items()
                    if k.lower() not in ["transfer-encoding", "content-encoding", "connection", "upgrade"]
                }
                stream_resp = web.StreamResponse(status=resp.status, headers=resp_headers)
                await stream_resp.prepare(request)
                async for chunk in resp.content.iter_chunked(65536):
                    await stream_resp.write(chunk)
                await stream_resp.write_eof()
                return stream_resp
        except Exception as e:
            return web.Response(status=502, text=f"Growth Library Proxy Hatası: {e}")

# ── Disk ve Klasör Boyut Analizörü ───────────────────────────────────────────

async def disk_page_handler(request):
    return web.Response(text=get_disk_html_content(), content_type="text/html")

TEKLIF_HTML_PATH = "/opt/data/fortis-teklif-yonetici/index.html"

async def teklif_page_handler(request):
    if os.path.exists(TEKLIF_HTML_PATH):
        with open(TEKLIF_HTML_PATH, "r", encoding="utf-8") as f:
            return web.Response(text=f.read(), content_type="text/html", charset="utf-8")
    return web.Response(text="Teklif Formu Düzenleyici bulunamadı.", status=404)

async def disk_overview_handler(request):
    total, used, free = shutil.disk_usage("/")
    used_pct = round((used / total) * 100, 1)
    def fmt(b):
        for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
            if b < 1024.0:
                return f"{b:.1f} {unit}"
            b /= 1024.0
        return f"{b:.1f} PB"
    return web.json_response({
        "total": total,
        "used": used,
        "free": free,
        "used_pct": used_pct,
        "total_str": fmt(total),
        "used_str": fmt(used),
        "free_str": fmt(free)
    })

IGNORE_SCAN_DIRS = {'/proc', '/sys', '/dev', '/run', '/etc'}

def calculate_folder_size(path):
    if path in IGNORE_SCAN_DIRS or any(path.startswith(ig + '/') for ig in IGNORE_SCAN_DIRS):
        return 0, 0
    total = 0
    count = 0
    try:
        for root, dirs, files in os.walk(path, followlinks=False):
            if any(root.startswith(ig) for ig in IGNORE_SCAN_DIRS):
                continue
            for f in files:
                try:
                    fp = os.path.join(root, f)
                    total += os.lstat(fp).st_size
                    count += 1
                except Exception:
                    pass
    except Exception:
        pass
    return total, count

async def disk_scan_handler(request):
    target_path = request.query.get("path", "/opt/data").strip()
    if not os.path.exists(target_path):
        return web.json_response({"error": "Dizin bulunamadı", "path": target_path})
    if not os.path.isdir(target_path):
        return web.json_response({"error": "Belirtilen yol bir dizin değil", "path": target_path})

    loop = asyncio.get_event_loop()
    def do_scan():
        items = []
        try:
            with os.scandir(target_path) as it:
                for entry in it:
                    if target_path == "/" and entry.name in ['proc', 'sys', 'dev', 'run']:
                        continue
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            sz, cnt = calculate_folder_size(entry.path)
                            items.append({
                                "name": entry.name,
                                "path": entry.path,
                                "is_dir": True,
                                "size": sz,
                                "file_count": cnt
                            })
                        else:
                            sz = entry.stat(follow_symlinks=False).st_size
                            items.append({
                                "name": entry.name,
                                "path": entry.path,
                                "is_dir": False,
                                "size": sz,
                                "file_count": 1
                            })
                    except Exception:
                        pass
        except Exception as e:
            return {"error": str(e), "items": []}
        items.sort(key=lambda x: x["size"], reverse=True)
        return {"path": target_path, "items": items}

    res = await loop.run_in_executor(None, do_scan)
    return web.json_response(res)

async def pdf_viewer_page_handler(request: web.Request) -> web.Response:
    viewer_path = "/opt/data/seo_rank_tracker/static/pdfjs/viewer.html"
    if os.path.exists(viewer_path):
        with open(viewer_path, "r", encoding="utf-8") as f:
            return web.Response(text=f.read(), content_type="text/html")
    return web.Response(status=404, text="PDF Viewer HTML template not found", content_type="text/plain")

async def pdf_stream_handler(request: web.Request) -> web.StreamResponse:
    raw_path = request.query.get("path") or request.query.get("file") or request.query.get("url") or ""
    if not raw_path:
        return web.Response(status=400, text="Dosya parametresi eksik", content_type="text/plain")

    # Sanitize and resolve file path
    resolved_path = raw_path
    if "/api/raw/" in resolved_path:
        sub = resolved_path.split("/api/raw/", 1)[1]
        resolved_path = os.path.join("/opt/data", sub.lstrip("/"))
    elif not resolved_path.startswith("/"):
        resolved_path = os.path.join("/opt/data", resolved_path.lstrip("/"))

    real_path = os.path.realpath(resolved_path)
    if not real_path.startswith("/opt/data") or not os.path.exists(real_path) or not os.path.isfile(real_path):
        return web.Response(status=404, text=f"PDF dosyası bulunamadı: {os.path.basename(real_path)}", content_type="text/plain")

    file_size = os.path.getsize(real_path)
    filename = os.path.basename(real_path)

    range_header = request.headers.get("Range")
    if range_header:
        try:
            ranges = range_header.replace("bytes=", "").split("-")
            start = int(ranges[0]) if ranges[0] else 0
            end = int(ranges[1]) if ranges[1] else file_size - 1
            length = end - start + 1
            headers = {
                "Content-Type": "application/pdf",
                "Content-Range": f"bytes {start}-{end}/{file_size}",
                "Content-Length": str(length),
                "Content-Disposition": f'inline; filename="{filename}"',
                "Accept-Ranges": "bytes"
            }
            resp = web.StreamResponse(status=206, headers=headers)
            await resp.prepare(request)
            with open(real_path, "rb") as f:
                f.seek(start)
                remaining = length
                while remaining > 0:
                    chunk_size = min(65536, remaining)
                    chunk = f.read(chunk_size)
                    if not chunk:
                        break
                    await resp.write(chunk)
                    remaining -= len(chunk)
            await resp.write_eof()
            return resp
        except Exception:
            pass

    headers = {
        "Content-Type": "application/pdf",
        "Content-Length": str(file_size),
        "Content-Disposition": f'inline; filename="{filename}"',
        "Accept-Ranges": "bytes"
    }
    resp = web.StreamResponse(status=200, headers=headers)
    await resp.prepare(request)
    with open(real_path, "rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            await resp.write(chunk)
    await resp.write_eof()
    return resp

def setup_proxies_and_tools(app: web.Application) -> None:
    """Proxy ve sistem analizör rotalarını uygulamaya bağlar."""
    app.router.add_get("/pdf-viewer", pdf_viewer_page_handler)
    app.router.add_get("/pdf-viewer/", pdf_viewer_page_handler)
    app.router.add_get("/pdf-stream", pdf_stream_handler)
    pdfjs_dir = "/opt/data/seo_rank_tracker/static/pdfjs"
    if not os.path.isdir(pdfjs_dir):
        pdfjs_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "pdfjs")
    if os.path.isdir(pdfjs_dir):
        app.router.add_static("/pdfjs", pdfjs_dir)
        app.router.add_static("/pdfjs/", pdfjs_dir)
    app.router.add_route("*", "/files", filebrowser_proxy_handler)
    app.router.add_route("*", "/files/{tail:.*}", filebrowser_proxy_handler)
    app.router.add_route("*", "/growth", instagram_growth_proxy_handler)
    app.router.add_route("*", "/growth/", instagram_growth_proxy_handler)
    app.router.add_route("*", "/growth/{tail:.*}", instagram_growth_proxy_handler)
    app.router.add_route("*", "/scraper", social_scraper_proxy_handler)
    app.router.add_route("*", "/scraper/", social_scraper_proxy_handler)
    app.router.add_route("*", "/scraper/{tail:.*}", social_scraper_proxy_handler)
    app.router.add_route("*", "/library", growth_library_proxy_handler)
    app.router.add_route("*", "/library/", growth_library_proxy_handler)
    app.router.add_route("*", "/library/{tail:.*}", growth_library_proxy_handler)
    app.router.add_route("*", "/meeting", meeting_assistant_proxy_handler)
    app.router.add_route("*", "/meeting/", meeting_assistant_proxy_handler)
    app.router.add_route("*", "/meeting/{tail:.*}", meeting_assistant_proxy_handler)
    app.router.add_get("/disk", disk_page_handler)
    app.router.add_get("/disk/", disk_page_handler)
    app.router.add_get("/api/disk/overview", disk_overview_handler)
    app.router.add_get("/api/disk/scan", disk_scan_handler)
    app.router.add_get("/teklif", teklif_page_handler)
    app.router.add_get("/teklif/", teklif_page_handler)
