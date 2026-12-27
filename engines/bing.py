"""
Bing Search Engine Adapter with Multi-Vertical & SERP Parsing
Türkiye / İstanbul Lokasyon & SERP Hijack Korumalı Mimari
"""

import base64
import urllib.parse
from typing import List, Optional, Any
from bs4 import BeautifulSoup

from .base import BaseEngine, SearchResultItem
from ..config import LOCATIONS

IGNORED_BING = [
    "bing.com", "microsoft.com", "msn.com", "live.com", "whatsapp.com",
    "orange.fr", "radioforen.de", "cylex.de", "firmania.de", "digital-print.net"
]

class BingEngine(BaseEngine):
    name = "bing"
    display_name = "Bing"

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
        cc = loc_data.get("bing_cc", "tr").upper()
        mkt = f"{language.lower()}-{cc.upper()}" if cc != "TR" else "tr-TR"
        encoded_query = urllib.parse.quote(keyword)

        endpoint = "search"
        if search_type == "images":
            endpoint = "images/search"
        elif search_type == "videos":
            endpoint = "videos/search"
        elif search_type == "shopping":
            endpoint = "shop"

        first_param = f"&first={(page - 1) * 10 + 1}" if page > 1 else ""
        return f"https://www.bing.com/{endpoint}?q={encoded_query}&cc={cc}&setlang={language}&mkt={mkt}&count={num_results}{first_param}&ensearch=0"

    def _decode_bing_url(self, href: str) -> str:
        """Bing'in şifreli /ck/a?! yönlendirme adresini orijinal hedef URL'ye çözer"""
        if "bing.com/ck/a" in href:
            try:
                parsed = urllib.parse.urlparse(href)
                query = urllib.parse.parse_qs(parsed.query)
                u_param = query.get("u", [None])[0]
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
        crawl_result: Optional[Any] = None,
        search_type: str = "web"
    ) -> List[SearchResultItem]:
        soup = BeautifulSoup(html, "html.parser")
        results: List[SearchResultItem] = []
        rank = 1

        if search_type == "images":
            img_links = soup.select("a.murl[href^='http'], div.imgpt a[href^='http']")
            for link in img_links:
                href = link.get("href", "")
                domain = self.clean_domain(href)
                if not domain or any(ign in domain for ign in IGNORED_BING):
                    continue
                if any(r.domain == domain for r in results):
                    continue
                results.append(SearchResultItem(rank=rank, title=domain, domain=domain, url=href, serp_type="image"))
                rank += 1
            if results:
                return results

        algo_items = soup.select("li.b_algo")
        for item in algo_items:
            link = item.select_one("h2 a[href^='http']") or item.select_one("a[href^='http']")
            if not link:
                continue

            raw_href = link.get("href", "")
            actual_url = self._decode_bing_url(raw_href)
            title = link.get_text(strip=True)
            domain = self.clean_domain(actual_url)

            if not domain or any(ign in domain for ign in IGNORED_BING):
                continue
            if any(r.domain == domain for r in results):
                continue

            results.append(SearchResultItem(
                rank=rank,
                title=title[:80] if title else domain,
                domain=domain,
                url=actual_url,
                serp_type="organic"
            ))
            rank += 1

        # KATI DOĞRULAMA FİLTRESİ:
        # Tencent Cloud sunucu IP'si Frankfurt olduğunda Bing aramayı sessizce Alman/Fransız SERP'e saptırır.
        # Bu durumda dönen kirli sonuçları doğrudan reddedip temiz fallback motoruna aktarıyoruz.
        has_foreign_hijack = any(
            any(f in r.domain for f in [
                "zhihu.com", "baidu.com", "52pojie", "dafont.com", "dict.leo.org",
                "rtl.de", "sendungverpasst.de", "démineur", "demineur", "wikibooks.org",
                "orange.fr", "radioforen.de", "cylex.de", "firmania.de", "digital-print.net",
                "whatsapp.com", "carfax.com", "chrysler.com", "jdpower.com"
            ])
            for r in results
        )

        # Eğer yabancı saptırma tespit edildiyse veya 2'den az sonuç geldiyse boş dön (tracker fallback'e geçsin)
        if has_foreign_hijack or len(results) < 2:
            return []

        return results

    def fetch_fallback_results(
        self,
        keyword: str,
        max_results: int = 30,
        location: str = "tr"
    ) -> List[SearchResultItem]:
        """
        Standalone modda harici Hermes/VPS bağımlılığı olmadan boş döner.
        Bing sonuçları doğrudan Playwright + çoklu sayfa üzerinden toplanır.
        """
        return []
