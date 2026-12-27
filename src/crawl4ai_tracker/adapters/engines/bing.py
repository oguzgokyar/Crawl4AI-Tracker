"""Bing Search Engine adapter."""

from __future__ import annotations

import base64
import urllib.parse
from typing import Any

from bs4 import BeautifulSoup

from ...core.config import LOCATIONS
from .base import BaseEngine, SearchResultItem, register_engine

IGNORED_BING = [
    "bing.com",
    "microsoft.com",
    "msn.com",
    "live.com",
    "whatsapp.com",
    "orange.fr",
    "radioforen.de",
    "cylex.de",
    "firmania.de",
    "digital-print.net",
]

FOREIGN_HIJACK_DOMAINS = [
    "zhihu.com",
    "baidu.com",
    "52pojie",
    "dafont.com",
    "dict.leo.org",
    "rtl.de",
    "sendungverpasst.de",
    "démineur",
    "demineur",
    "wikibooks.org",
    "orange.fr",
    "radioforen.de",
    "cylex.de",
    "firmania.de",
    "digital-print.net",
    "whatsapp.com",
    "carfax.com",
    "chrysler.com",
    "jdpower.com",
]


@register_engine("bing")
class BingEngine(BaseEngine):
    name = "bing"
    display_name = "Bing"
    supports_verticals = ("web", "images", "videos", "shopping")

    def build_search_url(
        self,
        keyword: str,
        location: str = "tr",
        language: str = "tr",
        num_results: int = 30,
        search_type: str = "web",
        page: int = 1,
    ) -> str:
        loc_data = LOCATIONS.get(location, LOCATIONS["tr"])
        cc = loc_data.get("bing_cc", "tr").upper()
        mkt = f"{language.lower()}-{cc}" if cc != "TR" else "tr-TR"
        encoded_query = urllib.parse.quote(keyword)

        endpoint_map = {
            "images": "images/search",
            "videos": "videos/search",
            "shopping": "shop",
        }
        endpoint = endpoint_map.get(search_type, "search")
        first_param = f"&first={(page - 1) * 10 + 1}" if page > 1 else ""
        return (
            f"https://www.bing.com/{endpoint}?q={encoded_query}"
            f"&cc={cc}&setlang={language}&mkt={mkt}&count={num_results}{first_param}&ensearch=0"
        )

    def _decode_bing_url(self, href: str) -> str:
        if "bing.com/ck/a" in href:
            try:
                parsed = urllib.parse.urlparse(href)
                u_param = urllib.parse.parse_qs(parsed.query).get("u", [None])[0]
                if u_param and u_param.startswith("a1"):
                    raw_b64 = u_param[2:]
                    raw_b64 += "=" * ((4 - len(raw_b64) % 4) % 4)
                    decoded = base64.b64decode(raw_b64).decode("utf-8", errors="ignore")
                    if decoded.startswith("http"):
                        return decoded
            except Exception:
                pass
        return href

    def parse_results(
        self,
        html: str,
        crawl_result: Any | None = None,
        search_type: str = "web",
    ) -> list[SearchResultItem]:
        soup = BeautifulSoup(html, "html.parser")
        results: list[SearchResultItem] = []
        rank = 1

        if search_type == "images":
            for link in soup.select("a.murl[href^='http'], div.imgpt a[href^='http']"):
                href = str(link.get("href", ""))
                domain = self.clean_domain(href)
                if not domain or any(ign in domain for ign in IGNORED_BING):
                    continue
                if any(r.domain == domain for r in results):
                    continue
                results.append(SearchResultItem(rank=rank, title=domain, domain=domain, url=href, serp_type="image"))
                rank += 1
            if results:
                return results

        for item in soup.select("li.b_algo"):
            link = item.select_one("h2 a[href^='http']") or item.select_one("a[href^='http']")
            if not link:
                continue
            actual_url = self._decode_bing_url(str(link.get("href", "")))
            title = link.get_text(strip=True)
            domain = self.clean_domain(actual_url)
            if not domain or any(ign in domain for ign in IGNORED_BING):
                continue
            if any(r.domain == domain for r in results):
                continue
            results.append(
                SearchResultItem(
                    rank=rank,
                    title=title[:80] if title else domain,
                    domain=domain,
                    url=actual_url,
                    serp_type="organic",
                )
            )
            rank += 1

        has_foreign_hijack = any(
            any(f in r.domain for f in FOREIGN_HIJACK_DOMAINS) for r in results
        )
        if has_foreign_hijack or len(results) < 2:
            return []
        return results
