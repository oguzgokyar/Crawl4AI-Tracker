"""Google Custom Search JSON API client and key tester."""

from __future__ import annotations

import urllib.parse
from typing import Any

import httpx

from ..engines.base import SearchResultItem


async def test_google_cse_key(api_key: str, cx: str) -> dict[str, Any]:
    params = {"key": api_key.strip(), "cx": cx.strip(), "q": "google", "num": 1}
    url = f"https://www.googleapis.com/customsearch/v1?{urllib.parse.urlencode(params)}"
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.get(url)
            if resp.status_code == 200:
                data = resp.json()
                items = data.get("items") or []
                return {
                    "success": True,
                    "status_code": 200,
                    "message": f"Bağlantı başarılı! {len(items)} sonuç alındı.",
                    "search_title": items[0].get("title", "") if items else "",
                }
            return {
                "success": False,
                "status_code": resp.status_code,
                "message": f"HTTP {resp.status_code}: {resp.text[:200]}",
            }
    except Exception as exc:
        return {"success": False, "status_code": 0, "message": f"Bağlantı hatası: {exc}"}


async def search_google_cse_page(
    *,
    api_key: str,
    cx: str,
    keyword: str,
    location: str,
    language: str,
    start_idx: int,
    num: int,
) -> tuple[int, list[SearchResultItem], str | None]:
    params = {
        "key": api_key,
        "cx": cx,
        "q": keyword,
        "gl": location.lower(),
        "hl": language.lower(),
        "num": num,
        "start": start_idx,
    }
    url = f"https://www.googleapis.com/customsearch/v1?{urllib.parse.urlencode(params)}"
    async with httpx.AsyncClient(timeout=12.0) as client:
        resp = await client.get(url)
        if resp.status_code != 200:
            return resp.status_code, [], resp.text[:200]
        data = resp.json()
        items: list[SearchResultItem] = []
        for idx, it in enumerate(data.get("items") or [], start=start_idx):
            link = str(it.get("link", ""))
            title = str(it.get("title", ""))
            domain = urllib.parse.urlparse(link).netloc.lower()
            if domain.startswith("www."):
                domain = domain[4:]
            if not domain:
                continue
            items.append(
                SearchResultItem(
                    rank=idx,
                    title=title[:80] if title else domain,
                    domain=domain,
                    url=link,
                    serp_type="organic",
                )
            )
        return 200, items, None
