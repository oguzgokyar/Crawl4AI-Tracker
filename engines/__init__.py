"""
Search Engines Module Init
"""

from typing import Dict, Type
from .base import BaseEngine, SearchResultItem, KeywordRankResult
from .google import GoogleEngine
from .duckduckgo import DuckDuckGoEngine
from .bing import BingEngine
from .yandex import YandexEngine

AVAILABLE_ENGINES: Dict[str, Type[BaseEngine]] = {
    "google": GoogleEngine,
    "duckduckgo": DuckDuckGoEngine,
    "bing": BingEngine,
    "yandex": YandexEngine
}

def get_engine(name: str) -> BaseEngine:
    engine_cls = AVAILABLE_ENGINES.get(name.lower())
    if not engine_cls:
        raise ValueError(f"Bilinmeyen arama motoru: '{name}'. Desteklenenler: {list(AVAILABLE_ENGINES.keys())}")
    return engine_cls()

__all__ = [
    "BaseEngine",
    "SearchResultItem",
    "KeywordRankResult",
    "GoogleEngine",
    "DuckDuckGoEngine",
    "BingEngine",
    "YandexEngine",
    "AVAILABLE_ENGINES",
    "get_engine"
]
