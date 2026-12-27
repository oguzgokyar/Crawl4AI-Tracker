"""Google Search Engine adapter."""

from __future__ import annotations

import urllib.parse
from typing import Any

from bs4 import BeautifulSoup

from ...core.config import LOCATIONS
from .base import BaseEngine, SearchResultItem, register_engine

IGNORED_DOMAINS = [
    "google.",
    "accounts.google.com",
    "support.google.com",
    "maps.google.com",
    "play.google.com",
    "policies.google.com",
    "youtube.com",
    "schema.org",
    "w3.org",
    "instagram.com",
    "twitter.com",
    "x.com",
    "tiktok.com",
    "linkedin.com",
    "pinterest.com",
]


def is_ignored_domain(domain: str) -> bool:
    if not domain:
        return True
    d = domain.lower()
    for ign in IGNORED_DOMAINS:
        ign_low = ign.lower()
        if ign_low.endswith("."):
            if d.startswith(ign_low) or f".{ign_low}" in d or d.startswith(ign_low[:-1]):
                return True
        elif d == ign_low or d.endswith("." + ign_low):
            return True
    return False


@register_engine("google")
class GoogleEngine(BaseEngine):
    name = "google"
    display_name = "Google"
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
        gl = loc_data.get("google_gl", "tr")
        encoded_query = urllib.parse.quote(keyword)

        tbm_map = {"images": "&tbm=isch", "videos": "&tbm=vid", "shopping": "&tbm=shop"}
        tbm_param = tbm_map.get(search_type, "")
        start_param = f"&start={(page - 1) * 10}" if page > 1 else ""

        return (
            f"https://www.google.com/search"
            f"?q={encoded_query}&hl={language}&gl={gl}{start_param}{tbm_param}"
        )

    def parse_results(
        self,
        html: str,
        crawl_result: Any | None = None,
        search_type: str = "web",
    ) -> list[SearchResultItem]:
        soup = BeautifulSoup(html, "html.parser")
        results: list[SearchResultItem] = []
        rank = 1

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

        if search_type == "images":
            for link in soup.select(
                "div[data-ri] a[href^='http'], a.FRaaf[href^='http'], div.isv-r a[href^='http']"
            ):
                href = str(link.get("href", ""))
                domain = self.clean_domain(href)
                if not domain or is_ignored_domain(domain) or any(r.domain == domain for r in results):
                    continue
                results.append(SearchResultItem(rank=rank, title=domain, domain=domain, url=href, serp_type="image"))
                rank += 1
            if results:
                return results

        elif search_type == "videos":
            for link in soup.select("div.g a[href^='http'], div[data-sokoban-container] a[href^='http']"):
                href = str(link.get("href", ""))
                title = link.get_text(strip=True)
                domain = self.clean_domain(href)
                if not domain or is_ignored_domain(domain) or any(r.domain == domain for r in results):
                    continue
                results.append(
                    SearchResultItem(rank=rank, title=title[:80] if title else domain, domain=domain, url=href, serp_type="video")
                )
                rank += 1
            if results:
                return results

        elif search_type == "shopping":
            for link in soup.select(
                "div.sh-dgr__content a[href^='http'], div.sh-pr__product-results a[href^='http']"
            ):
                href = str(link.get("href", ""))
                title = link.get_text(strip=True)
                domain = self.clean_domain(href)
                if not domain or is_ignored_domain(domain) or any(r.domain == domain for r in results):
                    continue
                results.append(
                    SearchResultItem(rank=rank, title=title[:80] if title else domain, domain=domain, url=href, serp_type="shopping")
                )
                rank += 1
            if results:
                return results

        organic_blocks = soup.select("div.tF2Cxc, div.yuRUbf")
        if organic_blocks:
            seen_domains: set[str] = set()
            for block in organic_blocks:
                h3 = block.find("h3")
                title = h3.get_text(strip=True) if h3 else ""
                domain = ""
                url = ""
                for cite in block.find_all("cite"):
                    cite_text = cite.get_text(strip=True)
                    raw = cite_text.split("›")[0].strip().split(" ")[0].strip()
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

                if not domain:
                    for a in block.find_all("a", href=True):
                        href = str(a.get("href", ""))
                        if href.startswith("http") and "google.com" not in href:
                            candidate = self.clean_domain(href)
                            if candidate and not is_ignored_domain(candidate):
                                domain = candidate
                                url = href
                                break

                if not domain or domain in seen_domains:
                    continue
                seen_domains.add(domain)
                results.append(
                    SearchResultItem(
                        rank=rank,
                        title=title[:80] if title else domain,
                        domain=domain,
                        url=url or f"https://{domain}",
                        serp_type="organic",
                    )
                )
                rank += 1

        if not results:
            seen_domains = set()
            for link in soup.select(
                "div.g a[href^='http'], div[data-sokoban-container] a[href^='http'], div#search a[href^='http']"
            ):
                href = str(link.get("href", ""))
                title = link.get_text(strip=True)
                domain = self.clean_domain(href)
                if not domain or is_ignored_domain(domain) or domain in seen_domains:
                    continue
                seen_domains.add(domain)
                results.append(
                    SearchResultItem(rank=rank, title=title[:80] if title else domain, domain=domain, url=href, serp_type="organic")
                )
                rank += 1

        if len(results) < 5 and crawl_result and hasattr(crawl_result, "links"):
            for link_obj in crawl_result.links.get("external", []):
                href = str(link_obj.get("href", ""))
                title = str(link_obj.get("text", "")).strip()
                domain = self.clean_domain(href)
                if not domain or is_ignored_domain(domain) or any(r.domain == domain for r in results):
                    continue
                results.append(
                    SearchResultItem(rank=rank, title=title[:80] if title else domain, domain=domain, url=href, serp_type="organic")
                )
                rank += 1

        return results
