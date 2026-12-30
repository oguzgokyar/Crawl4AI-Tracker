"""Application configuration and static SEO targeting profiles."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


def _resolve_default_web_dist() -> Path:
    env_dir = os.environ.get("SEO_WEB_DIST_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    cwd_dist = Path.cwd() / "web" / "dist"
    if cwd_dist.is_dir():
        return cwd_dist
    return PROJECT_ROOT / "web" / "dist"


class Settings(BaseSettings):
    """Environment-backed runtime configuration."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    app_name: str = "Crawl4AI Tracker"
    host: str = Field(default="0.0.0.0", alias="SEO_HOST")
    port: int = Field(default=8080, alias="PORT")

    data_dir: Path = Field(
        default_factory=lambda: Path(
            os.environ.get("SEO_DATA_DIR") or (PROJECT_ROOT / "data")
        )
    )
    db_path: Path | None = Field(default=None, alias="SEO_DB_PATH")
    legacy_reports_dir: Path = Field(
        default_factory=lambda: Path(
            os.environ.get("SEO_REPORTS_DIR") or (PROJECT_ROOT / "reports")
        )
    )
    vault_master_key: str = Field(default="", alias="VAULT_MASTER_KEY")

    browser_mode: str = Field(default="", alias="SEO_BROWSER_MODE")
    browser_profile_dir: str = Field(default="", alias="SEO_BROWSER_PROFILE_DIR")
    browser_cdp_url: str = Field(default="", alias="SEO_CDP_URL")
    shared_scripts_dir: str = Field(default="/opt/data/scripts", alias="SEO_SHARED_SCRIPTS_DIR")
    shared_browsers_dir: str = Field(default="/opt/data/browsers", alias="SEO_SHARED_BROWSERS_DIR")
    novnc_url: str = Field(default="", alias="SEO_NOVNC_URL")

    enable_scheduler: bool = Field(default=True, alias="SEO_ENABLE_SCHEDULER")
    scheduler_poll_seconds: int = Field(default=60, alias="SEO_SCHEDULER_POLL_SECONDS")

    telegram_bot_token: str = Field(default="", alias="TELEGRAM_BOT_TOKEN")
    telegram_allowed_users: str = Field(default="", alias="TELEGRAM_ALLOWED_USERS")

    agent_api_key: str = Field(default="", alias="SEO_AGENT_API_KEY")
    agent_readonly_key: str = Field(default="", alias="SEO_AGENT_READONLY_KEY")
    agent_allowed_hosts: str = Field(default="", alias="SEO_AGENT_ALLOWED_HOSTS")
    agent_rate_limit_rpm: int = Field(default=60, alias="SEO_AGENT_RATE_LIMIT_RPM")
    agent_expensive_rpm: int = Field(default=15, alias="SEO_AGENT_EXPENSIVE_RPM")
    agent_serp_cache_ttl: int = Field(default=14400, alias="SEO_AGENT_SERP_CACHE_TTL")
    agent_analytics_cache_ttl: int = Field(default=1800, alias="SEO_AGENT_ANALYTICS_CACHE_TTL")
    agent_ads_metrics_cache_ttl: int = Field(default=604800, alias="SEO_AGENT_ADS_METRICS_CACHE_TTL")

    github_repo: str = Field(
        default="oguzgokyar/Crawl4AI-Tracker", alias="SEO_GITHUB_REPO"
    )
    github_branch: str = Field(default="main", alias="SEO_GITHUB_BRANCH")
    github_release_tag: str = Field(default="latest", alias="SEO_GITHUB_RELEASE_TAG")
    github_token: str = Field(default="", alias="GITHUB_TOKEN")
    build_sha: str = Field(default="", alias="SEO_BUILD_SHA")
    build_time: str = Field(default="", alias="SEO_BUILD_TIME")

    web_dist_dir: Path = Field(
        default_factory=_resolve_default_web_dist,
        alias="SEO_WEB_DIST_DIR",
    )

    def resolved_db_path(self) -> Path:
        if self.db_path is not None:
            return self.db_path
        env_db = os.environ.get("SEO_DB_PATH")
        if env_db:
            return Path(env_db)
        env_data = os.environ.get("SEO_DATA_DIR")
        if env_data:
            return Path(env_data) / "seo_tracker.db"
        # Preserve existing root DB if present, otherwise store in project root
        return PROJECT_ROOT / "seo_tracker.db"

    def resolved_database_url(self) -> str:
        db_file = self.resolved_db_path().resolve()
        db_file.parent.mkdir(parents=True, exist_ok=True)
        return f"sqlite+aiosqlite:///{db_file.as_posix()}"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


DEVICE_PROFILES: dict[str, dict[str, Any]] = {
    "desktop": {
        "id": "desktop",
        "name": "Masaüstü (Desktop)",
        "viewport": {"width": 1920, "height": 1080},
        "user_agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
        ),
        "is_mobile": False,
        "has_touch": False,
    },
    "mobile": {
        "id": "mobile",
        "name": "Mobil (iPhone 15)",
        "viewport": {"width": 390, "height": 844},
        "user_agent": (
            "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) "
            "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"
        ),
        "is_mobile": True,
        "has_touch": True,
    },
}

LOCATIONS: dict[str, dict[str, Any]] = {
    "tr": {
        "id": "tr",
        "name": "Türkiye",
        "google_gl": "tr",
        "bing_cc": "tr",
        "yandex_lr": "11508",
        "ddg_kl": "tr-tr",
        "default_lang": "tr",
    },
    "us": {
        "id": "us",
        "name": "United States",
        "google_gl": "us",
        "bing_cc": "us",
        "yandex_lr": "84",
        "ddg_kl": "us-en",
        "default_lang": "en",
    },
    "de": {
        "id": "de",
        "name": "Deutschland",
        "google_gl": "de",
        "bing_cc": "de",
        "yandex_lr": "96",
        "ddg_kl": "de-de",
        "default_lang": "de",
    },
    "uk": {
        "id": "uk",
        "name": "United Kingdom",
        "google_gl": "uk",
        "bing_cc": "gb",
        "yandex_lr": "10393",
        "ddg_kl": "uk-en",
        "default_lang": "en",
    },
}

LANGUAGES: dict[str, dict[str, str]] = {
    "tr": {
        "id": "tr",
        "name": "Türkçe",
        "accept_language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
    },
    "en": {
        "id": "en",
        "name": "English",
        "accept_language": "en-US,en;q=0.9,tr;q=0.8",
    },
    "de": {
        "id": "de",
        "name": "Deutsch",
        "accept_language": "de-DE,de;q=0.9,en;q=0.8",
    },
}

SEARCH_TYPES: dict[str, dict[str, str]] = {
    "web": {"id": "web", "name": "Web (Organik)"},
    "images": {"id": "images", "name": "Görseller"},
    "videos": {"id": "videos", "name": "Videolar"},
    "shopping": {"id": "shopping", "name": "Alışveriş"},
}

DEFAULT_MAX_RESULTS = 30
DEFAULT_DELAY_SECONDS = 2.0
