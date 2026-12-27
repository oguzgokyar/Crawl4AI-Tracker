"""
Chrome Cookie Reader
---------------------
chrome_profile_seo'dan Google cookie'lerini okur.
Playwright persistent context API kullanır — şifre çözme gerekmez.
"""

import os
import json
import time
import asyncio
import tempfile
from typing import Dict

from .browser_runtime import DATA_DIR as _DATA_DIR, SEO as _SEO_RUNTIME

PROFILE_DIR = _SEO_RUNTIME.profile
CACHE_FILE = os.path.join(_DATA_DIR, "google_cookies.json")
CACHE_TTL_SECONDS = 3600
IMPORTANT_COOKIES = [
    "__Secure-ENID", "AEC", "NID", "SOCS",
    "SID", "HSID", "SSID", "__Secure-1PSID", "__Secure-3PSID",
    "__Secure-1PSIDTS", "__Secure-3PSIDTS", "__Secure-STRP",
    "CONSENT", "SEARCH_SAMESITE", "DV", "SNID"
]


def _export_cookies_sync() -> list:
    """Playwright ile persistent profile'dan Google cookie'lerini okur (ayrı thread içinde çalıştırarak event loop çakışmasını engeller)."""
    import concurrent.futures

    def _worker():
        async def _do():
            from playwright.async_api import async_playwright
            async with async_playwright() as p:
                ctx = await p.chromium.launch_persistent_context(
                    PROFILE_DIR,
                    headless=True,
                    args=["--no-sandbox", "--disable-dev-shm-usage"]
                )
                cookies = await ctx.cookies(["https://www.google.com", "https://google.com"])
                await ctx.close()
                return cookies

        new_loop = asyncio.new_event_loop()
        asyncio.set_event_loop(new_loop)
        try:
            return new_loop.run_until_complete(_do())
        finally:
            new_loop.close()

    # Eğer cache dosyası varsa ve son 1 saat içinde güncellendiyse doğrudan onu kullan
    if os.path.exists(CACHE_FILE):
        try:
            age = time.time() - os.path.getmtime(CACHE_FILE)
            if age < CACHE_TTL_SECONDS:
                with open(CACHE_FILE, "r", encoding="utf-8") as f:
                    cached = json.load(f)
                if cached and len(cached) > 0:
                    return cached
        except Exception:
            pass

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(_worker)
        return future.result(timeout=15)


def get_google_cookies() -> Dict[str, str]:
    """Google cookie'lerini {name: value} dict olarak döner."""
    if not os.path.exists(PROFILE_DIR):
        return {}
    try:
        cookies = _export_cookies_sync()
        # GOOGLE_ABUSE_EXEMPTION tek kullanımlık/kısa ömürlü olduğu için saklanmaz (Google 403 atar)
        result = {
            c["name"]: c["value"] for c in cookies 
            if c.get("value") and c.get("name") != "GOOGLE_ABUSE_EXEMPTION"
        }
        # Cache'e kaydet
        os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
        with open(CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(cookies, f)
        return result
    except Exception as e:
        print(f"[CookieReader] Playwright okuma hatası: {e}")
        # Cache'den dene
        if os.path.exists(CACHE_FILE):
            try:
                with open(CACHE_FILE, "r", encoding="utf-8") as f:
                    cookies = json.load(f)
                return {
                    c["name"]: c["value"] for c in cookies 
                    if c.get("value") and c.get("name") != "GOOGLE_ABUSE_EXEMPTION"
                }
            except Exception:
                pass
        return {}


def get_google_cookie_header() -> str:
    """crawl4ai'ye geçilecek Cookie header string'i döner."""
    cookies = get_google_cookies()
    if not cookies:
        print("[CookieReader] ⚠️ Profilde Google cookie bulunamadı — CAPTCHA riski yüksek")
        return ""

    parts = []
    found = []
    for name in IMPORTANT_COOKIES:
        if name in cookies:
            parts.append(f"{name}={cookies[name]}")
            found.append(name)
    for name, val in cookies.items():
        if name not in IMPORTANT_COOKIES:
            parts.append(f"{name}={val}")

    print(f"[CookieReader] ✅ {len(parts)} cookie yüklendi: {found}")
    return "; ".join(parts)


def has_valid_session() -> bool:
    """Google CAPTCHA bypass çerezleri (ENID, AEC, NID, SOCS vb.) varsa oturum geçerli."""
    def _is_valid(d: Dict[str, str]) -> bool:
        if not d:
            return False
        # Modern Google bot doğrulama bypass belirteçleri
        if "__Secure-ENID" in d and len(d["__Secure-ENID"]) > 10:
            return True
        if "AEC" in d and len(d["AEC"]) > 10:
            return True
        if "NID" in d and len(d["NID"]) > 10:
            return True
        if "SOCS" in d and len(d["SOCS"]) > 5:
            return True
        if "SID" in d and len(d["SID"]) > 20:
            return True
        return False

    # 1. Önce cache'e bak (hızlı)
    if os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE) as f:
                cookies = json.load(f)
            d = {c["name"]: c["value"] for c in cookies}
            if _is_valid(d):
                return True
        except Exception:
            pass

    # 2. Cache yoksa profili oku
    cookies = get_google_cookies()
    return _is_valid(cookies)


if __name__ == "__main__":
    print("=== Google Cookie Durumu ===")
    cookies = get_google_cookies()
    print(f"Toplam cookie: {len(cookies)}")
    for k, v in cookies.items():
        print(f"  {k} = {v[:60]}{'...' if len(v) > 60 else ''}")
    print()
    print(f"Geçerli oturum: {'✅ EVET' if has_valid_session() else '❌ HAYIR (NID/SOCS yok)'}")
    print()
    header = get_google_cookie_header()
    print(f"Cookie header uzunluğu: {len(header)} karakter")

