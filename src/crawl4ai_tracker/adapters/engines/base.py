"""Search engine adapter base class, SERP models, and plugin registry."""

from __future__ import annotations

import urllib.parse
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class SerpFeatures:
    maps: bool = False
    maps_position: int | None = None
    featured_snippet: bool = False
    images_pack: bool = False
    video_pack: bool = False
    social_profiles: list[str] = field(default_factory=list)
    ai_overview: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "maps": self.maps,
            "maps_position": self.maps_position,
            "featured_snippet": self.featured_snippet,
            "images_pack": self.images_pack,
            "video_pack": self.video_pack,
            "social_profiles": list(self.social_profiles),
            "ai_overview": self.ai_overview,
        }


@dataclass
class SearchResultItem:
    rank: int
    title: str
    domain: str
    url: str
    serp_type: str = "organic"


@dataclass
class KeywordRankResult:
    keyword: str
    engine: str
    found: bool
    rank: int | None
    url: str | None
    title: str | None
    top_competitors: list[SearchResultItem]
    total_results_checked: int
    search_type: str = "web"
    serp_features: SerpFeatures = field(default_factory=SerpFeatures)


class BaseEngine(ABC):
    name: str = "base"
    display_name: str = "Base Engine"
    supports_verticals: tuple[str, ...] = ("web", "images", "videos", "shopping")

    @abstractmethod
    def build_search_url(
        self,
        keyword: str,
        location: str = "tr",
        language: str = "tr",
        num_results: int = 30,
        search_type: str = "web",
        page: int = 1,
    ) -> str:
        """Build engine-specific search URL."""

    @abstractmethod
    def parse_results(
        self,
        html: str,
        crawl_result: Any | None = None,
        search_type: str = "web",
    ) -> list[SearchResultItem]:
        """Parse organic or vertical search results from raw HTML."""

    @staticmethod
    def normalize_target_domain(target_domain: str) -> str:
        raw = (target_domain or "").strip().lower()
        if not raw:
            return ""
        if "://" in raw:
            raw = urllib.parse.urlparse(raw).netloc.lower()
        else:
            raw = raw.split("/")[0].split("?")[0].split("#")[0]
        if ":" in raw:
            raw = raw.split(":")[0]
        if raw.startswith("www."):
            raw = raw[4:]
        return raw.strip(".")

    @classmethod
    def domains_match(cls, candidate_domain: str, target_domain: str) -> bool:
        cand = cls.normalize_target_domain(candidate_domain)
        tgt = cls.normalize_target_domain(target_domain)
        if not cand or not tgt:
            return False
        return cand == tgt or cand.endswith("." + tgt)

    @staticmethod
    def clean_domain(url: str) -> str:
        try:
            netloc = urllib.parse.urlparse(url).netloc.lower()
            if ":" in netloc:
                netloc = netloc.split(":")[0]
            if netloc.startswith("www."):
                netloc = netloc[4:]
            return netloc
        except Exception:
            return ""

    def detect_serp_features(
        self,
        html: str,
        target_domain: str,
        results: list[SearchResultItem],
    ) -> SerpFeatures:
        features = SerpFeatures()
        if not html:
            return features

        from bs4 import BeautifulSoup

        clean_target = self.normalize_target_domain(target_domain)
        brand_slug = clean_target.split(".")[0] if clean_target else ""
        soup = BeautifulSoup(html, "html.parser")
        serp_root = soup.select_one("#rso, #search, #b_results, #search-result") or soup
        root_html = str(serp_root).lower()

        local_blocks = serp_root.select(
            "div[data-local-attribute], div.VkpGBb, div.rllt__details, "
            "div.b_local, div.b_map, [data-cid] .Organic-Maps"
        )
        if local_blocks and clean_target:
            for idx, blk in enumerate(local_blocks, 1):
                blk_str = str(blk).lower()
                if clean_target in blk_str or (len(brand_slug) >= 4 and brand_slug in blk_str):
                    features.maps = True
                    features.maps_position = idx
                    break

        if serp_root.select_one(
            "div.xpdopen, div.IZ6rdc, div[data-attrid='wa:/description'], "
            "li.b_ans .b_focusTextLarge, li.b_entityTP"
        ):
            features.featured_snippet = True

        if serp_root.select_one(
            "div#imagebox_bigimages, g-scrolling-carousel img, div.islrc, div.ivg-i, li.b_ans .b_img"
        ):
            features.images_pack = True

        if (
            serp_root.select_one("div.RzdJxc, video-voyager, li.b_ans .b_videols, li.b_ans .b_vid")
            or "youtube.com/watch" in root_html
        ):
            features.video_pack = True

        socials: list[str] = []
        if brand_slug and len(brand_slug) >= 3:
            social_hosts = [
                ("instagram.com", "Instagram"),
                ("facebook.com", "Facebook"),
                ("linkedin.com", "LinkedIn"),
                ("twitter.com", "X"),
                ("x.com", "X"),
            ]
            for a in serp_root.find_all("a", href=True):
                href = str(a["href"])
                href_low = href.lower()
                host = self.clean_domain(href)
                if not host:
                    continue
                for soc, name in social_hosts:
                    if self.domains_match(host, soc) and (
                        clean_target in href_low or brand_slug in href_low
                    ) and name not in socials:
                        socials.append(name)
        features.social_profiles = socials

        if (
            serp_root.select_one("[data-attrid='AIOverview'], div.M8OgIe, div.YzCcne")
            or "ai overview" in root_html
            or "yapay zeka özeti" in root_html
        ):
            features.ai_overview = True

        return features

    def evaluate_target_domain(
        self,
        keyword: str,
        target_domain: str,
        results: list[SearchResultItem],
        max_rank: int = 30,
        search_type: str = "web",
        html: str = "",
    ) -> KeywordRankResult:
        clean_target = self.normalize_target_domain(target_domain)
        found_rank = None
        found_url = None
        found_title = None

        for item in results[:max_rank]:
            if self.domains_match(item.domain, clean_target):
                found_rank = item.rank
                found_url = item.url
                found_title = item.title
                break

        competitors = [r for r in results if not self.domains_match(r.domain, clean_target)][:5]
        serp_features = self.detect_serp_features(html, target_domain, results)

        return KeywordRankResult(
            keyword=keyword,
            engine=self.name,
            found=found_rank is not None,
            rank=found_rank,
            url=found_url,
            title=found_title,
            top_competitors=competitors,
            total_results_checked=min(len(results), max_rank),
            search_type=search_type,
            serp_features=serp_features,
        )


_ENGINE_REGISTRY: dict[str, type[BaseEngine]] = {}


def register_engine(name: str):
    """Decorator to register a search engine adapter in the plugin registry."""

    def _decorator(cls: type[BaseEngine]) -> type[BaseEngine]:
        key = name.strip().lower()
        cls.name = key
        _ENGINE_REGISTRY[key] = cls
        return cls

    return _decorator


def get_engine(name: str) -> BaseEngine:
    key = name.strip().lower()
    if key not in _ENGINE_REGISTRY:
        available = ", ".join(sorted(_ENGINE_REGISTRY.keys()))
        raise ValueError(f"Desteklenmeyen arama motoru: '{name}'. Mevcut: {available}")
    return _ENGINE_REGISTRY[key]()


def list_registered_engines() -> list[dict[str, Any]]:
    return [
        {
            "id": key,
            "name": cls.display_name,
            "supports_verticals": list(cls.supports_verticals),
        }
        for key, cls in _ENGINE_REGISTRY.items()
    ]
