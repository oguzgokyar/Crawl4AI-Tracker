"""
IndexNow Protokolü - Microsoft Bing & Yandex Anında İndeksleme ve Sitemap Ayrıştırıcı Motoru
"""

import urllib.request
import urllib.parse
import gzip
import io
import json
import xml.etree.ElementTree as ET
from typing import List, Dict, Any, Optional

INDEXNOW_ENDPOINTS = [
    "https://api.indexnow.org/indexnow",
    "https://www.bing.com/indexnow"
]

HTTP_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; Crawl4AI-SEO-Tracker/1.0; +https://github.com/unclecode/crawl4ai)",
    "Content-Type": "application/json; charset=utf-8"
}

def clean_domain_name(domain: str) -> str:
    """Domain adını temizler (https://, www. vb. arındırır)."""
    d = domain.lower().strip()
    d = d.replace("https://", "").replace("http://", "")
    d = d.split("/")[0].split("?")[0].strip()
    if d.startswith("www."):
        d = d[4:]
    return d

def fetch_content(url: str, timeout: int = 15) -> bytes:
    """Verilen URL'den veri çeker (gzip açma destekli)."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
            "Accept": "text/xml,application/xml,application/xhtml+xml,text/html;q=0.9,*/*;q=0.8",
            "Accept-Encoding": "gzip, deflate"
        }
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        if resp.info().get("Content-Encoding") == "gzip" or raw[:2] == b"\x1f\x8b":
            try:
                raw = gzip.decompress(raw)
            except Exception:
                pass
        return raw

def parse_sitemap_urls(sitemap_url: str, max_urls: int = 2000, current_depth: int = 0) -> List[Dict[str, str]]:
    """
    Sitemap veya sitemap_index.xml dosyasını özyinelemeli (recursive) ayrıştırıp
    tüm URL'leri ve varsa lastmod tarihlerini döner.
    """
    if current_depth > 3:
        return []

    collected_urls = []
    try:
        raw_xml = fetch_content(sitemap_url)
        # Namespace arındırarak XML ayrıştır
        root = ET.fromstring(raw_xml)
        
        # Tag temizleme (Namespace'leri strip et)
        tag_name = root.tag.split("}")[-1] if "}" in root.tag else root.tag

        # 1. Eğer Sitemap Index ise (Alt sitemap'ler içerir)
        if tag_name == "sitemapindex":
            for sitemap_node in root:
                loc_node = None
                for child in sitemap_node:
                    c_tag = child.tag.split("}")[-1]
                    if c_tag == "loc":
                        loc_node = child
                        break
                if loc_node is not None and loc_node.text:
                    sub_sitemap_url = loc_node.text.strip()
                    sub_results = parse_sitemap_urls(sub_sitemap_url, max_urls=max_urls, current_depth=current_depth + 1)
                    collected_urls.extend(sub_results)
                    if len(collected_urls) >= max_urls:
                        break

        # 2. Eğer Standart Urlset ise (Sayfa URL'leri içerir)
        elif tag_name == "urlset":
            for url_node in root:
                loc_text = None
                lastmod_text = None
                for child in url_node:
                    c_tag = child.tag.split("}")[-1]
                    if c_tag == "loc":
                        loc_text = child.text.strip() if child.text else None
                    elif c_tag == "lastmod":
                        lastmod_text = child.text.strip() if child.text else None
                
                if loc_text:
                    collected_urls.append({
                        "url": loc_text,
                        "lastmod": lastmod_text or "—"
                    })
                    if len(collected_urls) >= max_urls:
                        break

    except Exception as e:
        print(f"[Sitemap Parse Error] {sitemap_url}: {e}")

    # Tekrarları temizle
    seen = set()
    unique_list = []
    for item in collected_urls:
        u = item["url"]
        if u not in seen:
            seen.add(u)
            unique_list.append(item)

    return unique_list

def verify_indexnow_key_on_site(domain: str, api_key: str, key_location: Optional[str] = None) -> Dict[str, Any]:
    """
    Sitenin kök dizininde IndexNow doğrulama dosyasının (<key>.txt) var olup
    olmadığını ve anahtarın eşleşip eşleşmediğini canlı kontrol eder.
    """
    clean_d = clean_domain_name(domain)
    target_url = key_location.strip() if key_location else f"https://{clean_d}/{api_key.strip()}.txt"

    try:
        req = urllib.request.Request(
            target_url,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
                "Accept": "text/plain,*/*"
            }
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            status = resp.status
            content = resp.read().decode("utf-8", errors="ignore").strip()
            
            # Anahtar dosya içeriğinde tam veya kısmen geçiyor mu?
            key_matched = api_key.strip() in content
            return {
                "verified": key_matched,
                "status_code": status,
                "target_url": target_url,
                "content_preview": content[:100],
                "message": "Doğrulama başarılı! Anahtar sitede aktif." if key_matched else f"Dosya bulundu ancak içerik anahtarla eşleşmiyor (Gelen: '{content[:50]}')."
            }
    except urllib.error.HTTPError as he:
        return {
            "verified": False,
            "status_code": he.code,
            "target_url": target_url,
            "message": f"HTTP {he.code}: Doğrulama dosyası sitede bulunamadı ({target_url})."
        }
    except Exception as e:
        return {
            "verified": False,
            "status_code": 0,
            "target_url": target_url,
            "message": f"Bağlantı hatası: {e}"
        }

def submit_to_indexnow(
    domain: str,
    api_key: str,
    urls: List[str],
    key_location: Optional[str] = None
) -> Dict[str, Any]:
    """
    Belirtilen URL listesini resmi IndexNow / Bing API'sine POST eder.
    """
    clean_d = clean_domain_name(domain)
    clean_k = api_key.strip()
    key_loc = key_location.strip() if key_location else f"https://{clean_d}/{clean_k}.txt"

    # En fazla 10.000 URL IndexNow kotası
    url_list = [u.strip() for u in urls if u.strip()][:10000]

    payload = {
        "host": clean_d,
        "key": clean_k,
        "keyLocation": key_loc,
        "urlList": url_list
    }

    json_data = json.dumps(payload).encode("utf-8")
    results = []

    # Hem api.indexnow.org hem bing.com/indexnow uç noktalarına ilet
    primary_endpoint = "https://api.indexnow.org/indexnow"
    
    status_code = 0
    status_text = "Bilinmiyor"
    response_text = ""

    try:
        req = urllib.request.Request(
            primary_endpoint,
            data=json_data,
            headers=HTTP_HEADERS,
            method="POST"
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            status_code = resp.status
            response_text = resp.read().decode("utf-8", errors="ignore")
    except urllib.error.HTTPError as he:
        status_code = he.code
        response_text = he.read().decode("utf-8", errors="ignore")
    except Exception as e:
        status_code = 500
        response_text = str(e)

    # Status Kodlarının Standart IndexNow Yorumlanması
    if status_code == 200:
        status_text = "200 OK - Başarılı! URL'ler IndexNow tarafından kabul edildi ve doğrulanarak arama motoru dizinine iletildi."
    elif status_code == 202:
        status_text = "202 Accepted - İstek kabul edildi. Arama motorları anahtar doğrulaması sonrası sayfaları taramaya alacak."
    elif status_code == 400:
        status_text = "400 Bad Request - Geçersiz istek biçimi veya eksik veri."
    elif status_code == 403:
        status_text = "403 Forbidden - Anahtar geçersiz veya sitedeki doğrulama dosyası ile eşleşmiyor."
    elif status_code == 422:
        status_text = "422 Unprocessable - Gönderilen URL'ler bu alan adı ile uyuşmuyor."
    elif status_code == 429:
        status_text = "429 Too Many Requests - İndeksleme kotası aşıldı, lütfen biraz bekleyin."
    else:
        status_text = f"HTTP {status_code} - {response_text or 'Cevap yok'}"

    is_success = status_code in (200, 202)

    return {
        "success": is_success,
        "status_code": status_code,
        "status_text": status_text,
        "response_body": response_text,
        "total_submitted": len(url_list),
        "endpoint": primary_endpoint,
        "host": clean_d,
        "key": clean_k,
        "key_location": key_loc
    }
