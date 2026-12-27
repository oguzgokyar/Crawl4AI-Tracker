"""
Base Search Engine Adapter with SERP Features and Multi-Vertical Support
"""

import urllib.parse
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any

@dataclass
class SerpFeatures:
    maps: bool = False
    maps_position: Optional[int] = None
    featured_snippet: bool = False
    images_pack: bool = False
    video_pack: bool = False
    social_profiles: List[str] = field(default_factory=list)  # örn: ["instagram", "facebook"]
    ai_overview: bool = False

@dataclass
class SearchResultItem:
    rank: int
    title: str
    domain: str
    url: str
    serp_type: str = "organic"  # organic, map, snippet, image, video, shopping

@dataclass
class KeywordRankResult:
    keyword: str
    engine: str
    found: bool
    rank: Optional[int]
    url: Optional[str]
    title: Optional[str]
    top_competitors: List[SearchResultItem]
    total_results_checked: int
    search_type: str = "web"  # web, images, videos, shopping
    serp_features: SerpFeatures = field(default_factory=SerpFeatures)

class BaseEngine(ABC):
    name: str = "base"
    display_name: str = "Base Engine"

    @abstractmethod
    def build_search_url(
        self,
        keyword: str,
        location: str = "tr",
        language: str = "tr",
        num_results: int = 30,
        search_type: str = "web",
        page: int = 1
    ) -> str:
        """Arama motoruna ve arama tipine özel sorgu URL'si oluşturur."""
        pass

    @abstractmethod
    def parse_results(
        self,
        html: str,
        crawl_result: Optional[Any] = None,
        search_type: str = "web"
    ) -> List[SearchResultItem]:
        """Dönen sayfadan organik ve dikey arama sonuçlarını ayrıştırır."""
        pass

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
        """Tam domain veya alt-domain eşleştirmesi yapar (örn: betonax.com == blog.betonax.com, ama ax.com != betonax.com)."""
        cand = cls.normalize_target_domain(candidate_domain)
        tgt = cls.normalize_target_domain(target_domain)
        if not cand or not tgt:
            return False
        return cand == tgt or cand.endswith("." + tgt)

    def detect_serp_features(
        self,
        html: str,
        target_domain: str,
        results: List[SearchResultItem]
    ) -> SerpFeatures:
        """SERP içindeki Maps, Snippet, Görsel, Video, Sosyal Medya ve AI Overview bloklarını yanlış pozitif üretmeden tespit eder."""
        features = SerpFeatures()
        if not html:
            return features

        from bs4 import BeautifulSoup

        clean_target = self.normalize_target_domain(target_domain)
        brand_slug = clean_target.split(".")[0] if clean_target else ""
        soup = BeautifulSoup(html, "html.parser")
        serp_root = soup.select_one("#rso, #search, #b_results, #search-result") or soup
        root_html = str(serp_root).lower()

        # 1. Maps / Local Pack (sadece gerçek local pack konteyneri içinde hedef domain/marka varsa)
        local_blocks = serp_root.select(
            "div[data-local-attribute], div.VkpGBb, div.rllt__details, div.b_local, div.b_map, [data-cid] .Organic-Maps"
        )
        if local_blocks and clean_target:
            for idx, blk in enumerate(local_blocks, 1):
                blk_str = str(blk).lower()
                if clean_target in blk_str or (len(brand_slug) >= 4 and brand_slug in blk_str):
                    features.maps = True
                    features.maps_position = idx
                    break

        # 2. Featured Snippet / Doğrudan Cevap
        if serp_root.select_one(
            "div.xpdopen, div.IZ6rdc, div[data-attrid='wa:/description'], li.b_ans .b_focusTextLarge, li.b_entityTP"
        ):
            features.featured_snippet = True

        # 3. Görsel Paketi (Image Pack — üst sekme linklerini sayma, sadece sonuç içi görsel karuseli)
        if serp_root.select_one("div#imagebox_bigimages, g-scrolling-carousel img, div.islrc, div.ivg-i, li.b_ans .b_img"):
            features.images_pack = True

        # 4. Video Sonucu / Karuseli
        if serp_root.select_one("div.RzdJxc, video-voyager, li.b_ans .b_videols, li.b_ans .b_vid") or "youtube.com/watch" in root_html:
            features.video_pack = True

        # 5. Sosyal Medya Profilleri (sadece hedef marka/domain ile ilişkili sosyal linkler varsa)
        socials = []
        if brand_slug and len(brand_slug) >= 3:
            social_hosts = [
                ("instagram.com", "Instagram"),
                ("facebook.com", "Facebook"),
                ("linkedin.com", "LinkedIn"),
                ("twitter.com", "X"),
                ("x.com", "X"),
            ]
            for a in serp_root.find_all("a", href=True):
                href = a["href"]
                href_low = href.lower()
                host = self.clean_domain(href)
                if not host:
                    continue
                for soc, name in social_hosts:
                    if self.domains_match(host, soc) and (clean_target in href_low or brand_slug in href_low):
                        if name not in socials:
                            socials.append(name)
        features.social_profiles = socials

        # 6. AI Overview / SGE
        if (
            serp_root.select_one("[data-attrid='AIOverview'], div.M8OgIe, div.YzCcne")
            or "ai overview" in root_html
            or "yapay zeka özeti" in root_html
        ):
            features.ai_overview = True

        return features

    @staticmethod
    def clean_domain(url: str) -> str:
        """Verilen URL'den temizlenmiş domain adını (örn: example.com) döndürür."""
        try:
            netloc = urllib.parse.urlparse(url).netloc.lower()
            if ":" in netloc:
                netloc = netloc.split(":")[0]
            if netloc.startswith("www."):
                netloc = netloc[4:]
            return netloc
        except Exception:
            return ""

    def evaluate_target_domain(
        self,
        keyword: str,
        target_domain: str,
        results: List[SearchResultItem],
        max_rank: int = 30,
        search_type: str = "web",
        html: str = ""
    ) -> KeywordRankResult:
        """Ayrıştırılmış organik sonuçlar içinde hedef alan adının sırasını ve SERP varlığını tespit eder."""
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

        # Rakipler (hedef domain hariç ilk 5)
        competitors = [r for r in results if not self.domains_match(r.domain, clean_target)][:5]

        # SERP Varlık tespiti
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
            serp_features=serp_features
        )
