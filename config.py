"""
SEO Rank Tracker - Konfigürasyon ve Donanım/Konum Profilleri
"""

from typing import Dict, Any

DEVICE_PROFILES: Dict[str, Dict[str, Any]] = {
    "desktop": {
        "name": "Masaüstü (Desktop)",
        "viewport": {"width": 1920, "height": 1080},
        "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
        "is_mobile": False,
        "has_touch": False,
    },
    "mobile": {
        "name": "Mobil (Mobile - iPhone 15)",
        "viewport": {"width": 390, "height": 844},
        "user_agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1",
        "is_mobile": True,
        "has_touch": True,
    }
}

LOCATIONS: Dict[str, Dict[str, Any]] = {
    "tr": {
        "name": "Türkiye",
        "google_gl": "tr",
        "bing_cc": "tr",
        "yandex_lr": "11508",  # İstanbul / TR
        "ddg_kl": "tr-tr",
        "default_lang": "tr"
    },
    "us": {
        "name": "United States",
        "google_gl": "us",
        "bing_cc": "us",
        "yandex_lr": "84",
        "ddg_kl": "us-en",
        "default_lang": "en"
    },
    "de": {
        "name": "Deutschland",
        "google_gl": "de",
        "bing_cc": "de",
        "yandex_lr": "96",
        "ddg_kl": "de-de",
        "default_lang": "de"
    },
    "uk": {
        "name": "United Kingdom",
        "google_gl": "uk",
        "bing_cc": "gb",
        "yandex_lr": "10393",
        "ddg_kl": "uk-en",
        "default_lang": "en"
    }
}

LANGUAGES: Dict[str, Dict[str, str]] = {
    "tr": {
        "name": "Türkçe",
        "accept_language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7"
    },
    "en": {
        "name": "English",
        "accept_language": "en-US,en;q=0.9,tr;q=0.8"
    },
    "de": {
        "name": "Deutsch",
        "accept_language": "de-DE,de;q=0.9,en;q=0.8"
    }
}

SEARCH_TYPES: Dict[str, Dict[str, str]] = {
    "web": {"name": "Web (Organik)", "icon": "fa-globe"},
    "images": {"name": "Görseller", "icon": "fa-image"},
    "videos": {"name": "Videolar", "icon": "fa-video"},
    "shopping": {"name": "Alışveriş (Ürünler)", "icon": "fa-bag-shopping"}
}

DEFAULT_MAX_RESULTS = 30
DEFAULT_DELAY_SECONDS = 2.0
