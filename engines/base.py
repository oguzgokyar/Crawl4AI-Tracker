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
        search_type: str = "web"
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

    def detect_serp_features(
        self,
        html: str,
        target_domain: str,
        results: List[SearchResultItem]
    ) -> SerpFeatures:
        """SERP içindeki Maps, Snippet, Görsel, Video, Sosyal Medya ve AI Overview bloklarını tespit eder."""
        features = SerpFeatures()
        clean_target = target_domain.lower().replace("www.", "").strip()
        html_lower = html.lower()

        # 1. Maps / Local Pack
        if "local-results" in html_lower or "maps.google" in html_lower or "yandex.ru/maps" in html_lower or "data-local-attribute" in html_lower or "b_local" in html_lower or "b_map" in html_lower:
            if clean_target in html_lower:
                features.maps = True
                features.maps_position = 1

        # 2. Featured Snippet / Doğrudan Cevap
        if "featured snippet" in html_lower or "öne çıkan snippet" in html_lower or 'data-attrid="wa:/description"' in html_lower or "b_ans" in html_lower or "b_entitytp" in html_lower:
            features.featured_snippet = True

        # 3. Görsel Paketi (Image Pack)
        if "image pack" in html_lower or "tbm=isch" in html_lower or "görseller" in html_lower or "images for" in html_lower or "b_img" in html_lower:
            features.images_pack = True

        # 4. Video Sonucu / Karuseli
        if "youtube.com/watch" in html_lower or "video-carousel" in html_lower or "b_videols" in html_lower or "b_vid" in html_lower:
            features.video_pack = True

        # 5. Sosyal Medya Profilleri
        socials = []
        for soc, name in [("instagram.com", "Instagram"), ("facebook.com", "Facebook"), ("linkedin.com", "LinkedIn"), ("twitter.com", "X"), ("x.com", "X")]:
            if soc in html_lower and clean_target in html_lower:
                if name not in socials:
                    socials.append(name)
        features.social_profiles = socials

        # 6. AI Overview / SGE
        if "ai overview" in html_lower or "yapay zeka özeti" in html_lower or "generative-ai" in html_lower:
            features.ai_overview = True

        return features

    @staticmethod
    def clean_domain(url: str) -> str:
        """Verilen URL'den temizlenmiş domain adını (örn: example.com) döndürür."""
        try:
            netloc = urllib.parse.urlparse(url).netloc.lower()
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
        clean_target = target_domain.lower().replace("www.", "").strip()
        found_rank = None
        found_url = None
        found_title = None

        for item in results[:max_rank]:
            if clean_target in item.domain or item.domain in clean_target:
                found_rank = item.rank
                found_url = item.url
                found_title = item.title
                break

        # Rakipler (hedef domain hariç ilk 5)
        competitors = [r for r in results if clean_target not in r.domain][:5]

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
