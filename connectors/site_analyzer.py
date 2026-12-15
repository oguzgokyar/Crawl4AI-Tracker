"""
Site Tarama ve İçerik Özetleme Hattı (LLM Anahtar Kelime Keşfi İçin)
Sitemap + dahili link keşfi + BeautifulSoup içerik çıkarımı
"""

import asyncio
import re
import urllib.parse
from typing import Any, Awaitable, Callable, Dict, List, Optional

import aiohttp
from bs4 import BeautifulSoup

from ..indexnow import parse_sitemap_urls
from .base import DiscoveredKeyword
from .llm_client import extract_keywords_with_llm

SKIP_EXTENSIONS = (
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".ico",
    ".pdf", ".zip", ".rar", ".css", ".js", ".woff", ".woff2",
    ".mp4", ".mp3", ".xml", ".json",
)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
}


def _normalize_domain(domain: str) -> str:
    d = domain.lower().strip().replace("https://", "").replace("http://", "")
    d = d.split("/")[0].split("?")[0].strip()
    return d


def _is_same_domain(url: str, domain: str) -> bool:
    try:
        host = urllib.parse.urlparse(url).netloc.lower()
        clean_host = host[4:] if host.startswith("www.") else host
        clean_dom = domain[4:] if domain.startswith("www.") else domain
        return clean_host == clean_dom
    except Exception:
        return False


def _is_crawlable_url(url: str, domain: str) -> bool:
    if not url or not url.startswith(("http://", "https://")):
        return False
    if not _is_same_domain(url, domain):
        return False
    path = urllib.parse.urlparse(url).path.lower()
    if any(path.endswith(ext) for ext in SKIP_EXTENSIONS):
        return False
    if any(bad in path for bad in ("/wp-admin", "/wp-login", "/cart", "/checkout", "/my-account", "/feed")):
        return False
    return True


def extract_page_summary(url: str, html: str) -> Dict[str, Any]:
    """HTML içeriğinden başlık, meta description, H1-H3 ve temiz gövde özeti çıkarır."""
    soup = BeautifulSoup(html or "", "html.parser")
    for tag in soup(["script", "style", "noscript", "svg", "iframe", "nav", "footer"]):
        tag.decompose()

    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    meta_tag = soup.find("meta", attrs={"name": re.compile(r"^description$", re.I)})
    meta_desc = (meta_tag.get("content") or "").strip() if meta_tag else ""

    headings: List[str] = []
    for h_tag in soup.find_all(["h1", "h2", "h3"]):
        txt = h_tag.get_text(" ", strip=True)
        if txt and txt not in headings:
            headings.append(txt[:140])
        if len(headings) >= 12:
            break

    body_root = soup.find("main") or soup.find("article") or soup.body or soup
    raw_text = body_root.get_text(" ", strip=True) if body_root else ""
    clean_text = re.sub(r"\s+", " ", raw_text).strip()

    return {
        "url": url,
        "title": title[:160],
        "meta_description": meta_desc[:260],
        "headings": headings,
        "excerpt": clean_text[:1400],
    }


async def _fetch_html(session: aiohttp.ClientSession, url: str) -> Optional[str]:
    try:
        async with session.get(url, headers=HEADERS, timeout=aiohttp.ClientTimeout(total=15), allow_redirects=True) as resp:
            if resp.status >= 400:
                return None
            ctype = (resp.headers.get("Content-Type") or "").lower()
            if ctype and "html" not in ctype and "xml" not in ctype and "text" not in ctype:
                return None
            return await resp.text(errors="replace")
    except Exception:
        return None


async def discover_site_urls(
    domain: str,
    max_urls: int = 15,
    sitemap_url: Optional[str] = None,
    priority_paths: Optional[List[str]] = None,
) -> List[str]:
    """Domain için taranacak en önemli URL listesini çıkarır."""
    clean_dom = _normalize_domain(domain)
    base_url = f"https://{clean_dom}"
    candidates: List[str] = []
    seen = set()

    def _add(u: str):
        u_clean = u.split("#")[0].strip()
        if u_clean.endswith("/") and len(u_clean) > len(base_url) + 1:
            u_clean = u_clean.rstrip("/")
        if _is_crawlable_url(u_clean, clean_dom) and u_clean not in seen:
            seen.add(u_clean)
            candidates.append(u_clean)

    _add(base_url)

    # 1. Varsa öncelikli yollar (ör. GA4'ten gelen organik açılış sayfaları)
    for p in priority_paths or []:
        if p.startswith(("http://", "https://")):
            _add(p)
        elif p.startswith("/"):
            _add(f"{base_url}{p}")

    # 2. Sitemap URL'leri
    sitemaps_to_try = [sitemap_url.strip()] if sitemap_url and sitemap_url.strip() else [
        f"{base_url}/sitemap_index.xml",
        f"{base_url}/sitemap.xml",
        f"{base_url}/wp-sitemap.xml",
    ]
    for sm in sitemaps_to_try:
        if len(candidates) >= max_urls:
            break
        try:
            sm_items = await asyncio.to_thread(parse_sitemap_urls, sm, max_urls * 3)
            for item in sm_items:
                _add(item.get("url", ""))
                if len(candidates) >= max_urls * 2:
                    break
            if sm_items:
                break
        except Exception:
            continue

    # 3. Hala eksikse ana sayfadan dahili link keşfi
    if len(candidates) < max_urls:
        async with aiohttp.ClientSession() as session:
            home_html = await _fetch_html(session, base_url)
            if home_html:
                soup = BeautifulSoup(home_html, "html.parser")
                for a in soup.find_all("a", href=True):
                    abs_url = urllib.parse.urljoin(base_url, a["href"])
                    _add(abs_url)
                    if len(candidates) >= max_urls:
                        break

    return candidates[:max_urls]


async def analyze_site_with_llm(
    vault_id: int,
    domain: str,
    max_pages: int = 15,
    sitemap_url: Optional[str] = None,
    priority_paths: Optional[List[str]] = None,
    existing_keywords: Optional[List[str]] = None,
    excluded_keywords: Optional[List[str]] = None,
    language: str = "tr",
    model: Optional[str] = None,
    target_count: int = 30,
    extra_instructions: str = "",
    progress_cb: Optional[Callable[[str, int, int], Awaitable[None]]] = None,
) -> Dict[str, Any]:
    """Site sayfalarını tarar, özetler ve CLIProxyAPI LLM ile anahtar kelime adayları üretir."""
    capped_pages = max(1, min(int(max_pages), 30))
    urls = await discover_site_urls(
        domain=domain,
        max_urls=capped_pages,
        sitemap_url=sitemap_url,
        priority_paths=priority_paths,
    )
    if not urls:
        raise RuntimeError(f"'{domain}' için taranabilir sayfa bulunamadı.")

    sem = asyncio.Semaphore(5)
    summaries: List[Dict[str, Any]] = []

    async with aiohttp.ClientSession() as session:
        async def _worker(idx: int, u: str):
            async with sem:
                if progress_cb:
                    await progress_cb(f"Sayfa taranıyor: {u}", idx, len(urls))
                html = await _fetch_html(session, u)
                if html:
                    summary = extract_page_summary(u, html)
                    if summary["title"] or summary["excerpt"]:
                        summaries.append(summary)

        await asyncio.gather(*[_worker(i, u) for i, u in enumerate(urls, 1)])

    if not summaries:
        raise RuntimeError(f"'{domain}' sayfalarından okunabilir HTML içeriği çekilemedi.")

    if progress_cb:
        await progress_cb("LLM anahtar kelime analizi yapılıyor...", len(urls), len(urls))

    used_model, keywords = await extract_keywords_with_llm(
        vault_id=vault_id,
        domain=_normalize_domain(domain),
        pages_summary=summaries,
        existing_keywords=existing_keywords,
        excluded_keywords=excluded_keywords,
        language=language,
        target_count=target_count,
        model=model,
        extra_instructions=extra_instructions,
    )

    return {
        "pages_scanned": len(summaries),
        "urls": [s["url"] for s in summaries],
        "model": used_model,
        "keywords": keywords,
    }
