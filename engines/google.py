"""
Google Search Engine Adapter with Multi-Vertical (Web, Images, Videos, Shopping) & SERP Parsing
"""

import urllib.parse
from typing import List, Optional, Any
from bs4 import BeautifulSoup

from .base import BaseEngine, SearchResultItem
from ..config import LOCATIONS

IGNORED_DOMAINS = [
    "google.", "accounts.google.com", "support.google.com",
    "maps.google.com", "play.google.com", "policies.google.com",
    "youtube.com", "schema.org", "w3.org",
    "instagram.com", "twitter.com", "x.com", "tiktok.com",
    "linkedin.com", "pinterest.com",
]

def is_ignored_domain(domain: str) -> bool:
    if not domain:
        return True
    d = domain.lower()
    for ign in IGNORED_DOMAINS:
        ign = ign.lower()
        if ign.endswith("."):
            if d.startswith(ign) or f".{ign}" in d or d.startswith(ign[:-1]):
                return True
        else:
            if d == ign or d.endswith("." + ign):
                return True
    return False

class GoogleEngine(BaseEngine):
    name = "google"
    display_name = "Google"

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
        gl = loc_data.get("google_gl", "tr")
        encoded_query = urllib.parse.quote(keyword)

        # Dikey arama tbm parametresi
        tbm_param = ""
        if search_type == "images":
            tbm_param = "&tbm=isch"
        elif search_type == "videos":
            tbm_param = "&tbm=vid"
        elif search_type == "shopping":
            tbm_param = "&tbm=shop"

        start_param = f"&start={(page - 1) * 10}" if page > 1 else ""

        # Türkiye için yerel google.com.tr alan adı kullanılır (bot filtrelerine takılan cr/uule/pws yükü kaldırılır)
        if location == "tr":
            return (
                f"https://www.google.com.tr/search"
                f"?q={encoded_query}"
                f"&hl={language}"
                f"&gl=tr"
                f"&num={num_results}"
                f"{start_param}"
                f"{tbm_param}"
            )

        # Diğer ülkeler için standart google.com
        return (
            f"https://www.google.com/search"
            f"?q={encoded_query}"
            f"&hl={language}"
            f"&gl={gl}"
            f"&num={num_results}"
            f"{start_param}"
            f"{tbm_param}"
        )

    def parse_results(
        self,
        html: str,
        crawl_result: Optional[Any] = None,
        search_type: str = "web"
    ) -> List[SearchResultItem]:
        soup = BeautifulSoup(html, "html.parser")
        results: List[SearchResultItem] = []
        rank = 1

        # Bot doğrulaması (CAPTCHA/Challenge) kontrolü — büyük organik SERP sayfalarını yanlışlıkla eleme
        html_lower = html.lower()
        has_organic_dom = bool(soup.select_one("div.tF2Cxc, div.yuRUbf, div#rso h3"))
        if not has_organic_dom and (
            "solvesimplechallenge" in html_lower
            or "unusual traffic" in html_lower
            or "sıra dışı bir trafik" in html_lower
            or "alışılmadık bir trafik" in html_lower
            or (len(html) < 40000 and "recaptcha" in html_lower)
        ):
            return []

        # 1. Görseller Arama Modu
        if search_type == "images":
            img_blocks = soup.select("div[data-ri] a[href^='http'], a.FRaaf[href^='http'], div.isv-r a[href^='http']")
            for link in img_blocks:
                href = link.get("href", "")
                domain = self.clean_domain(href)
                if not domain or is_ignored_domain(domain):
                    continue
                if any(r.domain == domain for r in results):
                    continue
                results.append(SearchResultItem(rank=rank, title=domain, domain=domain, url=href, serp_type="image"))
                rank += 1
            if results:
                return results

        # 2. Videolar Arama Modu
        elif search_type == "videos":
            vid_links = soup.select("div.g a[href^='http'], div[data-sokoban-container] a[href^='http']")
            for link in vid_links:
                href = link.get("href", "")
                title = link.get_text(strip=True)
                domain = self.clean_domain(href)
                if not domain or is_ignored_domain(domain):
                    continue
                if any(r.domain == domain for r in results):
                    continue
                results.append(SearchResultItem(rank=rank, title=title[:80] if title else domain, domain=domain, url=href, serp_type="video"))
                rank += 1
            if results:
                return results

        # 3. Alışveriş Arama Modu
        elif search_type == "shopping":
            shop_items = soup.select("div.sh-dgr__content a[href^='http'], div.sh-pr__product-results a[href^='http']")
            for link in shop_items:
                href = link.get("href", "")
                title = link.get_text(strip=True)
                domain = self.clean_domain(href)
                if not domain or is_ignored_domain(domain):
                    continue
                if any(r.domain == domain for r in results):
                    continue
                results.append(SearchResultItem(rank=rank, title=title[:80] if title else domain, domain=domain, url=href, serp_type="shopping"))
                rank += 1
            if results:
                return results

        # 4. Standart Organik Web Arama Modu
        # Strateji 1: tF2Cxc / yuRUbf container'larından cite tag'i ile domain al (yeni Google formatı)
        organic_blocks = soup.select("div.tF2Cxc, div.yuRUbf")
        if organic_blocks:
            seen_domains = set()
            for block in organic_blocks:
                h3 = block.find("h3")
                title = h3.get_text(strip=True) if h3 else ""

                # cite tag'lerinden URL formatında olanı bul
                domain = ""
                url = ""
                for cite in block.find_all("cite"):
                    cite_text = cite.get_text(strip=True)
                    raw = cite_text.split("›")[0].strip().split(" ")[0].strip()
                    # URL formatında mı? (http ile başlıyor ya da nokta içeren domain)
                    if raw.startswith("http"):
                        candidate = self.clean_domain(raw)
                    elif "." in raw and len(raw) > 4 and not raw[0].isdigit():
                        candidate = raw.replace("www.", "").split("/")[0].strip()
                    else:
                        continue
                    if candidate and not is_ignored_domain(candidate):
                        domain = candidate
                        url = raw if raw.startswith("http") else f"https://{candidate}"
                        break

                # cite'te URL yoksa <a> tag'inden domain'i al
                if not domain:
                    for a in block.find_all("a", href=True):
                        href = a.get("href", "")
                        if href.startswith("http") and "google.com" not in href:
                            candidate = self.clean_domain(href)
                            if candidate and not is_ignored_domain(candidate):
                                domain = candidate
                                url = href
                                break

                if not domain:
                    continue
                if domain in seen_domains:
                    continue
                seen_domains.add(domain)

                results.append(SearchResultItem(
                    rank=rank,
                    title=title[:80] if title else domain,
                    domain=domain,
                    url=url or f"https://{domain}",
                    serp_type="organic"
                ))
                rank += 1

        # Strateji 2: Eski format (div.g) — sonuç çıkmadıysa dene
        if not results:
            container_links = soup.select("div.g a[href^='http'], div[data-sokoban-container] a[href^='http'], div#search a[href^='http']")
            seen_domains = set()
            for link in container_links:
                href = link.get("href", "")
                title = link.get_text(strip=True)
                domain = self.clean_domain(href)
                if not domain or is_ignored_domain(domain):
                    continue
                if domain in seen_domains:
                    continue
                seen_domains.add(domain)
                results.append(SearchResultItem(
                    rank=rank,
                    title=title[:80] if title else domain,
                    domain=domain,
                    url=href,
                    serp_type="organic"
                ))
                rank += 1

        # Harici linkler fallback
        if len(results) < 5 and crawl_result and hasattr(crawl_result, "links"):
            ext_links = crawl_result.links.get("external", [])
            for link_obj in ext_links:
                href = link_obj.get("href", "")
                title = link_obj.get("text", "").strip()
                domain = self.clean_domain(href)

                if not domain or is_ignored_domain(domain):
                    continue
                if any(r.domain == domain for r in results):
                    continue

                results.append(SearchResultItem(
                    rank=rank,
                    title=title[:80] if title else domain,
                    domain=domain,
                    url=href,
                    serp_type="organic"
                ))
                rank += 1

        return results

    def fetch_fallback_results(
        self,
        keyword: str,
        max_results: int = 30,
        location: str = "tr"
    ) -> List[SearchResultItem]:
        """
        CAPTCHA/bot koruması tetiklendiğinde boş döner.
        Çözüm: Google Custom Search API Havuzu veya manuel CAPTCHA çözümü.
        """
        print(f"[Google] CAPTCHA/boş yanıt — '{keyword}' için sonuç alınamadı.")
        return []
