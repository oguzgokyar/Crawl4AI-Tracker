"""IndexNow HTTP client & recursive XML sitemap parser."""

from __future__ import annotations

import contextlib
import gzip
import json
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any

from ...core.domain import normalize_domain

HTTP_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; Crawl4AI-SEO-Tracker/2.0)",
    "Content-Type": "application/json; charset=utf-8",
}


def _fetch_bytes(url: str, timeout: int = 15) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/128.0.0.0 Safari/537.36",
            "Accept": "text/xml,application/xml,text/html;q=0.9,*/*;q=0.8",
            "Accept-Encoding": "gzip, deflate",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        if resp.info().get("Content-Encoding") == "gzip" or raw[:2] == b"\x1f\x8b":
            with contextlib.suppress(Exception):
                raw = gzip.decompress(raw)
        return raw


def parse_sitemap_urls(
    sitemap_url: str, max_urls: int = 2000, current_depth: int = 0
) -> list[dict[str, str]]:
    if current_depth > 3:
        return []
    collected: list[dict[str, str]] = []
    try:
        root = ET.fromstring(_fetch_bytes(sitemap_url))
        tag = root.tag.split("}")[-1] if "}" in root.tag else root.tag
        if tag == "sitemapindex":
            for node in root:
                loc = next((c.text.strip() for c in node if c.tag.split("}")[-1] == "loc" and c.text), None)
                if loc:
                    collected.extend(parse_sitemap_urls(loc, max_urls=max_urls, current_depth=current_depth + 1))
                    if len(collected) >= max_urls:
                        break
        elif tag == "urlset":
            for node in root:
                loc = None
                lastmod = None
                for c in node:
                    ctag = c.tag.split("}")[-1]
                    if ctag == "loc" and c.text:
                        loc = c.text.strip()
                    elif ctag == "lastmod" and c.text:
                        lastmod = c.text.strip()
                if loc:
                    collected.append({"url": loc, "lastmod": lastmod or "—"})
                    if len(collected) >= max_urls:
                        break
    except Exception:
        pass

    seen: set[str] = set()
    unique: list[dict[str, str]] = []
    for item in collected:
        if item["url"] not in seen:
            seen.add(item["url"])
            unique.append(item)
    return unique


def verify_indexnow_key_on_site(
    domain: str, api_key: str, key_location: str | None = None
) -> dict[str, Any]:
    clean_d = normalize_domain(domain)
    target_url = key_location.strip() if key_location else f"https://{clean_d}/{api_key.strip()}.txt"
    try:
        req = urllib.request.Request(target_url, headers={"User-Agent": "Mozilla/5.0", "Accept": "text/plain,*/*"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            content = resp.read().decode("utf-8", errors="ignore").strip()
            matched = api_key.strip() in content
            return {
                "verified": matched,
                "status_code": resp.status,
                "target_url": target_url,
                "message": (
                    "Doğrulama başarılı! Anahtar sitede aktif."
                    if matched
                    else f"Dosya bulundu ancak içerik anahtarla eşleşmiyor ('{content[:50]}')."
                ),
            }
    except urllib.error.HTTPError as he:
        return {
            "verified": False,
            "status_code": he.code,
            "target_url": target_url,
            "message": f"HTTP {he.code}: Doğrulama dosyası bulunamadı ({target_url}).",
        }
    except Exception as exc:
        return {
            "verified": False,
            "status_code": 0,
            "target_url": target_url,
            "message": f"Bağlantı hatası: {exc}",
        }


def submit_to_indexnow(
    domain: str, api_key: str, urls: list[str], key_location: str | None = None
) -> dict[str, Any]:
    clean_d = normalize_domain(domain)
    clean_k = api_key.strip()
    key_loc = key_location.strip() if key_location else f"https://{clean_d}/{clean_k}.txt"
    url_list = [u.strip() for u in urls if u.strip()][:10000]
    payload = {"host": clean_d, "key": clean_k, "keyLocation": key_loc, "urlList": url_list}

    endpoint = "https://api.indexnow.org/indexnow"
    status_code = 0
    response_text = ""
    try:
        req = urllib.request.Request(
            endpoint, data=json.dumps(payload).encode("utf-8"), headers=HTTP_HEADERS, method="POST"
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            status_code = resp.status
            response_text = resp.read().decode("utf-8", errors="ignore")
    except urllib.error.HTTPError as he:
        status_code = he.code
        response_text = he.read().decode("utf-8", errors="ignore")
    except Exception as exc:
        status_code = 500
        response_text = str(exc)

    status_map = {
        200: "200 OK — URL'ler IndexNow tarafından kabul edildi.",
        202: "202 Accepted — İstek kabul edildi; anahtar doğrulaması sonrası taranacak.",
        400: "400 Bad Request — Geçersiz istek biçimi.",
        403: "403 Forbidden — Anahtar sitedeki doğrulama dosyasıyla eşleşmiyor.",
        422: "422 Unprocessable — URL'ler bu alan adıyla uyuşmuyor.",
        429: "429 Too Many Requests — İndeksleme kotası aşıldı.",
    }
    return {
        "success": status_code in (200, 202),
        "status_code": status_code,
        "status_text": status_map.get(status_code, f"HTTP {status_code} — {response_text or 'Cevap yok'}"),
        "response_body": response_text,
        "total_submitted": len(url_list),
        "endpoint": endpoint,
    }
