"""
Yandex Search Engine Adapter with Multi-Vertical & SERP Parsing
"""

import urllib.parse
from typing import List, Optional, Any
from bs4 import BeautifulSoup

from .base import BaseEngine, SearchResultItem
from ..config import LOCATIONS

IGNORED_YANDEX = ["yandex.com", "yandex.com.tr", "ya.ru", "yandex.ru", "dzen.ru"]

class YandexEngine(BaseEngine):
    name = "yandex"
    display_name = "Yandex"

    def build_search_url(
        self,
        keyword: str,
        location: str = "tr",
        language: str = "tr",
        num_results: int = 30,
        search_type: str = "web",
        page: int = 1
    ) -> str:
        loc_data = LOCATIONS.get(location, LOCATIONS["tr"])
        lr = loc_data.get("yandex_lr", "11508")
        encoded_query = urllib.parse.quote(keyword)
        page_param = f"&p={page - 1}" if page > 1 else ""

        if search_type == "images":
            return f"https://yandex.com.tr/gorsel/search?text={encoded_query}&lr={lr}{page_param}"
        elif search_type == "videos":
            return f"https://yandex.com.tr/video/search?text={encoded_query}&lr={lr}{page_param}"

        return f"https://yandex.com.tr/search/?text={encoded_query}&lr={lr}{page_param}"

    def parse_results(
        self,
        html: str,
        crawl_result: Optional[Any] = None,
        search_type: str = "web"
    ) -> List[SearchResultItem]:
        soup = BeautifulSoup(html, "html.parser")
        results: List[SearchResultItem] = []
        rank = 1

        # Yandex modern SERP kapsayıcıları
        items = soup.select("#search-result > li, ul#search-result > li, li.serp-item, [data-cid]")
        for item in items:
            # 1. Başlık etiketini bul
            h2 = item.select_one("h2")
            title = h2.get_text(strip=True) if h2 else ""

            # 2. Asıl hedef linki bul
            link = (
                (h2.select_one("a[href^='http']") if h2 else None)
                or item.select_one("h2 a[href^='http']")
                or item.select_one("a.organic__url[href^='http']")
                or item.select_one("a.Link[href^='http']")
                or item.select_one("a[href^='http']")
            )
            if not link:
                continue

            href = link.get("href", "")
            if not title:
                title = link.get_text(strip=True)

            domain = self.clean_domain(href)

            if not domain or any(ign in domain for ign in IGNORED_YANDEX):
                continue
            if any(r.domain == domain for r in results):
                continue

            results.append(SearchResultItem(
                rank=rank,
                title=title[:80] if title else domain,
                domain=domain,
                url=href,
                serp_type="image" if search_type == "images" else ("video" if search_type == "videos" else "organic")
            ))
            rank += 1

        return results
