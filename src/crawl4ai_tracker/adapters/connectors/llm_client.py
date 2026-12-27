"""CLIProxyAPI (OpenAI-compatible) LLM client & site content analyzer."""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
import urllib.parse
from typing import Any

import httpx
from bs4 import BeautifulSoup

from ...core.domain import normalize_domain
from .base import DiscoveredKeyword
from .google_auth import SecretLoader, VerifyCallback

SKIP_EXTENSIONS = (
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".ico",
    ".pdf", ".zip", ".rar", ".css", ".js", ".woff", ".woff2",
    ".mp4", ".mp3", ".xml", ".json",
)

CRAWL_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/128.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


def normalize_cliproxy_base_url(raw_url: str | None) -> str:
    return (raw_url or "http://127.0.0.1:8317/v1").strip().rstrip("/")


async def _cliproxy_config(vault_id: int, load_secret: SecretLoader) -> dict[str, str]:
    secret = await load_secret(vault_id)
    if not secret:
        raise ValueError(f"Vault kaydı bulunamadı (id={vault_id}).")
    if secret["provider"] != "cliproxy":
        raise ValueError("Seçilen Vault kaydı CLIProxyAPI sağlayıcısı değil.")
    p = secret["payload"]
    return {
        "base_url": normalize_cliproxy_base_url(p.get("base_url")),
        "api_key": (p.get("api_key") or "").strip(),
        "default_model": (p.get("default_model") or "").strip(),
    }


def _headers(api_key: str) -> dict[str, str]:
    h = {"Content-Type": "application/json"}
    if api_key:
        h["Authorization"] = f"Bearer {api_key}"
    return h


def _parse_model_entries(data: Any) -> list[dict[str, str]]:
    raw_items = (data.get("data") or data.get("models") or []) if isinstance(data, dict) else []
    by_id: dict[str, dict[str, str]] = {}
    for item in raw_items:
        if isinstance(item, dict):
            mid = str(item.get("id") or item.get("name") or "").strip()
            owner = str(item.get("owned_by") or item.get("provider") or "").strip()
        else:
            mid = str(item).strip()
            owner = ""
        if mid and mid not in by_id:
            by_id[mid] = {"id": mid, "owned_by": owner}
    return [by_id[k] for k in sorted(by_id)]


async def probe_cliproxy_models(base_url: str, api_key: str = "") -> list[dict[str, str]]:
    clean_base = normalize_cliproxy_base_url(base_url)
    candidates = [f"{clean_base}/models"]
    if not clean_base.endswith("/v1"):
        candidates.append(f"{clean_base}/v1/models")

    last_err = ""
    async with httpx.AsyncClient(timeout=15.0) as client:
        for url in candidates:
            resp = await client.get(url, headers=_headers(api_key.strip()))
            if resp.status_code == 200:
                return _parse_model_entries(resp.json())
            last_err = f"HTTP {resp.status_code}: {resp.text[:200]}"
            if resp.status_code != 404:
                break
    raise RuntimeError(f"CLIProxyAPI model listesi alınamadı ({last_err})")


async def list_cliproxy_model_entries(
    vault_id: int, load_secret: SecretLoader, mark_verified: VerifyCallback
) -> list[dict[str, str]]:
    cfg = await _cliproxy_config(vault_id, load_secret)
    try:
        entries = await probe_cliproxy_models(cfg["base_url"], cfg["api_key"])
    except Exception as exc:
        await mark_verified(vault_id, False, str(exc)[:240])
        raise
    await mark_verified(vault_id, True, None)
    return entries


async def list_cliproxy_models(
    vault_id: int, load_secret: SecretLoader, mark_verified: VerifyCallback
) -> list[str]:
    entries = await list_cliproxy_model_entries(vault_id, load_secret, mark_verified)
    return [e["id"] for e in entries]


def parse_llm_keywords_json(raw_text: str) -> list[dict[str, Any]]:
    cleaned = (raw_text or "").strip()
    if not cleaned:
        return []
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, re.IGNORECASE)
    if fence:
        cleaned = fence.group(1).strip()

    parsed: Any = None
    try:
        parsed = json.loads(cleaned)
    except Exception:
        match = re.search(r"(\{[\s\S]*\}|\[[\s\S]*\])", cleaned)
        if match:
            try:
                parsed = json.loads(match.group(1))
            except Exception:
                parsed = None

    items = (
        parsed.get("keywords") or parsed.get("items") or parsed.get("results") or []
        if isinstance(parsed, dict)
        else (parsed if isinstance(parsed, list) else [])
    )
    out: list[dict[str, Any]] = []
    for it in items:
        if isinstance(it, str) and it.strip():
            out.append({"keyword": it.strip()})
        elif isinstance(it, dict):
            kw = str(it.get("keyword") or it.get("term") or it.get("query") or "").strip()
            if kw:
                out.append(
                    {
                        "keyword": kw,
                        "intent": str(it.get("intent") or "").strip() or None,
                        "score": it.get("score") or it.get("priority"),
                        "page_url": str(it.get("page_url") or it.get("url") or "").strip() or None,
                        "reason": str(it.get("reason") or it.get("notes") or "").strip() or None,
                    }
                )
    return out


def extract_page_summary(url: str, html: str) -> dict[str, Any]:
    soup = BeautifulSoup(html or "", "html.parser")
    for tag in soup(["script", "style", "noscript", "svg", "iframe", "nav", "footer"]):
        tag.decompose()
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    meta_tag = soup.find("meta", attrs={"name": re.compile(r"^description$", re.I)})
    meta_desc = str(meta_tag.get("content") or "").strip() if meta_tag else ""
    headings: list[str] = []
    for h_tag in soup.find_all(["h1", "h2", "h3"]):
        txt = h_tag.get_text(" ", strip=True)
        if txt and txt not in headings:
            headings.append(txt[:140])
        if len(headings) >= 12:
            break
    root = soup.find("main") or soup.find("article") or soup.body or soup
    clean_text = re.sub(r"\s+", " ", root.get_text(" ", strip=True) if root else "").strip()
    return {
        "url": url,
        "title": title[:160],
        "meta_description": meta_desc[:260],
        "headings": headings,
        "excerpt": clean_text[:1400],
    }


async def analyze_site_with_llm(
    *,
    vault_id: int,
    domain: str,
    load_secret: SecretLoader,
    mark_verified: VerifyCallback,
    sitemap_parser: Any,
    max_pages: int = 15,
    sitemap_url: str | None = None,
    priority_paths: list[str] | None = None,
    existing_keywords: list[str] | None = None,
    excluded_keywords: list[str] | None = None,
    language: str = "tr",
    model: str | None = None,
    target_count: int = 30,
    extra_instructions: str = "",
) -> dict[str, Any]:
    clean_dom = normalize_domain(domain)
    base_url = f"https://{clean_dom}"
    capped = max(1, min(int(max_pages), 30))

    candidates: list[str] = []
    seen: set[str] = set()

    def _add(u: str) -> None:
        u_clean = u.split("#")[0].strip()
        if not u_clean.startswith(("http://", "https://")):
            return
        host = urllib.parse.urlparse(u_clean).netloc.lower().removeprefix("www.")
        path = urllib.parse.urlparse(u_clean).path.lower()
        if host != clean_dom or any(path.endswith(ext) for ext in SKIP_EXTENSIONS):
            return
        if any(bad in path for bad in ("/wp-admin", "/wp-login", "/cart", "/checkout", "/feed")):
            return
        if u_clean not in seen:
            seen.add(u_clean)
            candidates.append(u_clean)

    _add(base_url)
    for p in priority_paths or []:
        _add(p if p.startswith(("http://", "https://")) else f"{base_url}{p}")

    sitemaps = (
        [sitemap_url.strip()]
        if sitemap_url and sitemap_url.strip()
        else [f"{base_url}/sitemap_index.xml", f"{base_url}/sitemap.xml", f"{base_url}/wp-sitemap.xml"]
    )
    for sm in sitemaps:
        if len(candidates) >= capped:
            break
        try:
            sm_items = await asyncio.to_thread(sitemap_parser, sm, capped * 3)
            for item in sm_items:
                _add(item.get("url", ""))
            if sm_items:
                break
        except Exception:
            continue

    summaries: list[dict[str, Any]] = []
    sem = asyncio.Semaphore(5)

    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True, headers=CRAWL_HEADERS) as client:
        if len(candidates) < capped:
            try:
                home_resp = await client.get(base_url)
                if home_resp.status_code < 400:
                    soup = BeautifulSoup(home_resp.text, "html.parser")
                    for a in soup.find_all("a", href=True):
                        _add(urllib.parse.urljoin(base_url, str(a["href"])))
                        if len(candidates) >= capped:
                            break
            except Exception:
                pass

        async def _worker(u: str) -> None:
            async with sem:
                try:
                    resp = await client.get(u)
                    if resp.status_code < 400 and "html" in (resp.headers.get("content-type") or "html").lower():
                        s = extract_page_summary(u, resp.text)
                        if s["title"] or s["excerpt"]:
                            summaries.append(s)
                except Exception:
                    pass

        await asyncio.gather(*[_worker(u) for u in candidates[:capped]])

    if not summaries:
        raise RuntimeError(f"'{domain}' sayfalarından okunabilir HTML içeriği çekilemedi.")

    cfg = await _cliproxy_config(vault_id, load_secret)
    chosen_model = (model or cfg["default_model"]).strip()
    if not chosen_model:
        avail = await list_cliproxy_models(vault_id, load_secret, mark_verified)
        if not avail:
            raise ValueError("CLIProxyAPI üzerinde aktif model bulunamadı.")
        chosen_model = avail[0]

    lang_label = {"tr": "Türkçe", "en": "İngilizce", "de": "Almanca"}.get(language.lower(), language)
    prompt_body = {
        "task": f"'{clean_dom}' için en değerli {target_count} yeni SEO anahtar kelimesi çıkar.",
        "target_language": lang_label,
        "do_not_repeat_active": (existing_keywords or [])[:120],
        "do_not_suggest_excluded": (excluded_keywords or [])[:80],
        "extra_instructions": extra_instructions.strip() or None,
        "scanned_pages": summaries[:25],
        "output_schema": {
            "keywords": [{"keyword": "...", "intent": "commercial", "score": 88, "page_url": "", "reason": "..."}]
        },
    }

    async with httpx.AsyncClient(timeout=120.0) as client:
        resp = await client.post(
            f"{cfg['base_url']}/chat/completions",
            headers=_headers(cfg["api_key"]),
            json={
                "model": chosen_model,
                "temperature": 0.3,
                "messages": [
                    {
                        "role": "system",
                        "content": "Sen kıdemli bir SEO stratejistisin. Yalnızca geçerli JSON dön.",
                    },
                    {"role": "user", "content": json.dumps(prompt_body, ensure_ascii=False)},
                ],
            },
        )
        if resp.status_code != 200:
            detail = resp.text[:220].strip()
            await mark_verified(vault_id, False, f"LLM HTTP {resp.status_code}: {detail}")
            raise RuntimeError(f"CLIProxyAPI hatası (HTTP {resp.status_code}): {detail}")
        raw_data = resp.json()

    choices = raw_data.get("choices") or []
    content = ((choices[0].get("message") or {}).get("content") or "") if choices else ""
    parsed = parse_llm_keywords_json(content)
    if not parsed:
        raise RuntimeError("LLM yanıtından geçerli anahtar kelime JSON'u ayrıştırılamadı.")

    await mark_verified(vault_id, True, None)
    seen_kw: set[str] = set()
    keywords: list[DiscoveredKeyword] = []
    for item in parsed:
        kw = item["keyword"]
        if kw.lower() in seen_kw:
            continue
        seen_kw.add(kw.lower())
        score_val = None
        if item.get("score") is not None:
            with contextlib.suppress(Exception):
                score_val = max(1, min(100, int(item["score"])))
        keywords.append(
            DiscoveredKeyword(
                keyword=kw,
                source="llm",
                intent=item.get("intent"),
                score=score_val,
                page_url=item.get("page_url"),
                notes=item.get("reason") or f"LLM ({chosen_model})",
                extra={"model": chosen_model},
            )
        )
    keywords.sort(key=lambda x: x.score or 0, reverse=True)
    return {
        "pages_scanned": len(summaries),
        "urls": [s["url"] for s in summaries],
        "model": chosen_model,
        "keywords": keywords,
    }
