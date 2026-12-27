"""Common candidate keyword discovery model."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class DiscoveredKeyword:
    keyword: str
    source: str  # gsc | google_ads | ga4 | llm
    clicks: int | None = None
    impressions: int | None = None
    ctr: float | None = None
    position: float | None = None
    search_volume: int | None = None
    competition: str | None = None
    cpc_low: float | None = None
    cpc_high: float | None = None
    sessions: int | None = None
    conversions: float | None = None
    intent: str | None = None
    score: int | None = None
    page_url: str | None = None
    notes: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def to_metrics_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data.pop("keyword", None)
        data.pop("source", None)
        return {k: v for k, v in data.items() if v is not None and v != {} and v != ""}

    def to_api_dict(self) -> dict[str, Any]:
        return {
            "keyword": self.keyword.strip(),
            "source": self.source,
            "metrics": self.to_metrics_dict(),
        }
