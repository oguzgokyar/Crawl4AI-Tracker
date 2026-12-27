"""DuckDuckGo Search Engine adapter."""

from __future__ import annotations

import urllib.parse
from typing import Any

from bs4 import BeautifulSoup

from ...core.config import LOCATIONS
from .base import BaseEngine, SearchResultItem, register_engine


@register_engine("duckduckgo")
class DuckDuckGoEngine(BaseEngine):
    name = "duckduckgo"
    display_name = "DuckDuckGo"
    supports_verticals = ("web",)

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
        kl = loc_data.get("ddg_kl", "tr-tr")
        encoded_query = urllib.parse.quote(keyword)
        offset_param = f"&s={(page - 1) * 10}&dc={(page - 1) * 10 + 1}" if page > 1 else ""
        return f"https://html.duckduckgo.com/html/?q={encoded_query}&kl={kl}{offset_param}"

    def parse_results(
        self,
        html: str,
        crawl_result: Any | None = None,
        search_type: str = "web",
    ) -> list[SearchResultItem]:
        soup = BeautifulSoup(html, "html.parser")
        results: list[SearchResultItem] = []
        rank = 1

        for div in soup.find_all("div", class_="result"):
            title_tag = div.find("a", class_="result__a")
            if not title_tag:
                continue

            raw_href = str(title_tag.get("href", ""))
            title = title_tag.get_text(strip=True)
            actual_url = raw_href

            if "//duckduckgo.com/l/?uddg=" in raw_href:
                try:
                    prefixed = "https:" + raw_href if raw_href.startswith("//") else raw_href
                    parsed_qs = urllib.parse.parse_qs(urllib.parse.urlparse(prefixed).query)
                    if "uddg" in parsed_qs:
                        actual_url = parsed_qs["uddg"][0]
                except Exception:
                    actual_url = raw_href

            domain = self.clean_domain(actual_url)
            if not domain or "duckduckgo.com" in domain:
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

        return results
