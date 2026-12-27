"""LLM-powered 1-10 keyword relevance scoring for discovered search queries."""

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
from .google_auth import SecretLoader, VerifyCallback
from .llm_client import (
    CRAWL_HEADERS,
    SKIP_EXTENSIONS,
    _cliproxy_config,
    _headers,
    extract_page_summary,
    list_cliproxy_models,
)


def parse_relevance_scores_json(raw_text: str) -> dict[str, dict[str, Any]]:
    """Parse LLM JSON output into {keyword_lower: {score: 1..10, reason: str}}."""
    cleaned = (raw_text or "").strip()
    if not cleaned:
        return {}
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, re.IGNORECASE)
    if fence:
        cleaned = fence.group(1).strip()

    parsed: Any = None
    try:
        parsed = json.loads(cleaned)
    except Exception:
        match = re.search(r"(\{[\s\S]*\}|\[[\s\S]*\])", cleaned)
        if match:
            with contextlib.suppress(Exception):
                parsed = json.loads(match.group(1))

    items = (
        parsed.get("scores") or parsed.get("keywords") or parsed.get("results") or []
        if isinstance(parsed, dict)
        else (parsed if isinstance(parsed, list) else [])
    )
    out: dict[str, dict[str, Any]] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        kw = str(item.get("keyword") or item.get("query") or item.get("term") or "").strip()
        if not kw:
            continue
        raw_score = item.get("score")
        if raw_score is None:
            raw_score = item.get("relevance_score")
        score_val: int | None = None
        if raw_score is not None:
            with contextlib.suppress(Exception):
                score_val = max(1, min(10, int(round(float(raw_score)))))
        if score_val is None:
            continue
        reason = str(item.get("reason") or item.get("notes") or "").strip()[:120]
        out[kw.lower()] = {"score": score_val, "reason": reason}
    return out


async def _fetch_site_context(domain: str, max_pages: int = 5) -> list[dict[str, Any]]:
    """Fetch homepage + a few key internal pages to ground LLM relevance scoring."""
    clean_dom = normalize_domain(domain)
    base_url = f"https://{clean_dom}"
    urls: list[str] = [base_url]
    seen: set[str] = {base_url}
    summaries: list[dict[str, Any]] = []

    def _add(u: str) -> None:
        clean_u = u.split("#")[0].strip()
        if not clean_u.startswith(("http://", "https://")):
            return
        parsed = urllib.parse.urlparse(clean_u)
        host = parsed.netloc.lower().removeprefix("www.")
        path = parsed.path.lower()
        if host != clean_dom or any(path.endswith(ext) for ext in SKIP_EXTENSIONS):
            return
        if any(bad in path for bad in ("/wp-admin", "/wp-login", "/cart", "/checkout", "/feed")):
            return
        if clean_u not in seen and len(urls) < max_pages:
            seen.add(clean_u)
            urls.append(clean_u)

    async with httpx.AsyncClient(timeout=12.0, follow_redirects=True, headers=CRAWL_HEADERS) as client:
        try:
            home = await client.get(base_url)
            if home.status_code < 400:
                summaries.append(extract_page_summary(base_url, home.text))
                soup = BeautifulSoup(home.text, "html.parser")
                for a in soup.find_all("a", href=True):
                    _add(urllib.parse.urljoin(base_url, str(a["href"])))
                    if len(urls) >= max_pages:
                        break
        except Exception:
            return summaries

        async def _worker(u: str) -> None:
            try:
                resp = await client.get(u)
                if resp.status_code < 400 and "html" in (resp.headers.get("content-type") or "html").lower():
                    s = extract_page_summary(u, resp.text)
                    if s["title"] or s["excerpt"]:
                        summaries.append(s)
            except Exception:
                pass

        if len(urls) > 1:
            await asyncio.gather(*[_worker(u) for u in urls[1:]])

    return summaries[:max_pages]


async def score_keywords_relevance(
    *,
    vault_id: int,
    domain: str,
    keywords: list[str],
    load_secret: SecretLoader,
    mark_verified: VerifyCallback,
    existing_keywords: list[str] | None = None,
    business_context: str = "",
    model: str | None = None,
    batch_size: int = 50,
) -> dict[str, Any]:
    """Score each keyword 1-10 for relevance to `domain` using CLIProxyAPI."""
    clean_dom = normalize_domain(domain)
    unique_kws: list[str] = []
    seen_low: set[str] = set()
    for kw in keywords:
        k = kw.strip()
        if k and k.lower() not in seen_low:
            seen_low.add(k.lower())
            unique_kws.append(k)

    if not unique_kws:
        raise ValueError("Puanlanacak anahtar kelime bulunamadı.")

    cfg = await _cliproxy_config(vault_id, load_secret)
    chosen_model = (model or cfg["default_model"]).strip()
    if not chosen_model:
        avail = await list_cliproxy_models(vault_id, load_secret, mark_verified)
        if not avail:
            raise ValueError("CLIProxyAPI üzerinde aktif model bulunamadı.")
        chosen_model = avail[0]

    site_pages = await _fetch_site_context(clean_dom, max_pages=5)
    compact_pages = [
        {
            "url": p["url"],
            "title": p["title"],
            "meta": p["meta_description"][:180],
            "headings": p["headings"][:8],
            "excerpt": p["excerpt"][:500],
        }
        for p in site_pages
    ]

    step = max(10, min(int(batch_size), 100))
    all_scores: dict[str, dict[str, Any]] = {}
    batches = 0

    system_prompt = (
        "Sen kıdemli bir SEO uzmanısın. Verilen web sitesinin gerçek iş alanına göre her arama "
        "sorgusunu 1 ile 10 arasında alaka düzeyi puanı ile değerlendir. "
        "1-3: Tamamen alakasız, spam, bahis, farklı sektör veya marka karışması. "
        "4-6: Kısmen ilgili, çok genel veya düşük dönüşüm niyetli. "
        "7-10: Doğrudan sitenin ürün/hizmetleriyle alakalı, değerli SEO anahtar kelimesi. "
        "Yalnızca geçerli JSON dön; her girdi kelimesini birebir aynı yazımla geri ver."
    )

    async with httpx.AsyncClient(timeout=120.0) as client:
        for i in range(0, len(unique_kws), step):
            chunk = unique_kws[i : i + step]
            batches += 1
            payload = {
                "domain": clean_dom,
                "business_context": business_context.strip() or None,
                "existing_active_keywords": (existing_keywords or [])[:40],
                "site_pages": compact_pages,
                "keywords_to_score": chunk,
                "output_schema": {
                    "scores": [
                        {
                            "keyword": "birebir girdi kelimesi",
                            "score": 9,
                            "reason": "kısa Türkçe gerekçe (maks 60 karakter)",
                        }
                    ]
                },
            }
            resp = await client.post(
                f"{cfg['base_url']}/chat/completions",
                headers=_headers(cfg["api_key"]),
                json={
                    "model": chosen_model,
                    "temperature": 0.1,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
                    ],
                },
            )
            if resp.status_code != 200:
                detail = resp.text[:240].strip()
                await mark_verified(vault_id, False, f"LLM HTTP {resp.status_code}: {detail}")
                raise RuntimeError(f"CLIProxyAPI hatası (HTTP {resp.status_code}): {detail}")
            raw_data = resp.json()
            choices = raw_data.get("choices") or []
            content = ((choices[0].get("message") or {}).get("content") or "") if choices else ""
            parsed = parse_relevance_scores_json(content)
            all_scores.update(parsed)

    if not all_scores:
        raise RuntimeError("LLM yanıtından geçerli alaka puanları ayrıştırılamadı.")

    await mark_verified(vault_id, True, None)
    return {
        "model": chosen_model,
        "batches_used": batches,
        "pages_scanned": len(compact_pages),
        "scores": all_scores,
    }
