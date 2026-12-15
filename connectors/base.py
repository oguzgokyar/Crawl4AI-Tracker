"""
Ortak Aday Anahtar Kelime Veri Modeli
"""

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Optional


@dataclass
class DiscoveredKeyword:
    keyword: str
    source: str  # 'gsc', 'google_ads', 'ga4', 'llm'
    clicks: Optional[int] = None
    impressions: Optional[int] = None
    ctr: Optional[float] = None
    position: Optional[float] = None
    search_volume: Optional[int] = None
    competition: Optional[str] = None
    cpc_low: Optional[float] = None
    cpc_high: Optional[float] = None
    sessions: Optional[int] = None
    conversions: Optional[float] = None
    intent: Optional[str] = None
    score: Optional[int] = None
    page_url: Optional[str] = None
    notes: Optional[str] = None
    extra: Dict[str, Any] = field(default_factory=dict)

    def to_metrics_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data.pop("keyword", None)
        data.pop("source", None)
        return {k: v for k, v in data.items() if v is not None and v != {} and v != ""}

    def to_api_dict(self) -> Dict[str, Any]:
        return {
            "keyword": self.keyword.strip(),
            "source": self.source,
            "metrics": self.to_metrics_dict(),
        }
