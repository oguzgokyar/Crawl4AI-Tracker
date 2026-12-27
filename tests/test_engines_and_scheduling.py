"""Unit tests for search engine adapters and timezone-aware scheduling arithmetic."""

from __future__ import annotations

from datetime import datetime

import pytest

from crawl4ai_tracker.adapters.engines import get_engine, list_registered_engines
from crawl4ai_tracker.modules.scheduler.arithmetic import (
    UTC,
    in_window,
    next_due,
    normalize_settings,
)


def test_registered_engines_and_url_builders() -> None:
    ids = {e["id"] for e in list_registered_engines()}
    assert {"google", "bing", "yandex", "duckduckgo"}.issubset(ids)

    google = get_engine("google")
    url = google.build_search_url("beton silim", location="tr", language="tr", page=2)
    assert "www.google.com/search" in url
    assert "start=10" in url
    assert "num=" not in url

    bing = get_engine("bing")
    assert "bing.com/search" in bing.build_search_url("beton silim", location="tr")

    yandex = get_engine("yandex")
    assert "yandex.com.tr/search" in yandex.build_search_url("beton silim", location="tr")

    ddg = get_engine("duckduckgo")
    assert "duckduckgo.com/html" in ddg.build_search_url("beton silim", location="tr")


def test_google_domain_matching_avoids_suffix_false_positive() -> None:
    google = get_engine("google")
    assert google.domains_match("blog.betonax.com", "betonax.com") is True
    assert google.domains_match("www.betonax.com", "https://betonax.com/") is True
    assert google.domains_match("ax.com", "betonax.com") is False
    assert google.domains_match("notbetonax.com", "betonax.com") is False


def test_schedule_arithmetic_validation_and_windows() -> None:
    norm = normalize_settings(
        {
            "enabled": True,
            "schedule_mode": "fixed_time",
            "run_time": "03:30",
            "timezone": "Europe/Istanbul",
            "weekdays": [0, 2, 4],
            "window_enabled": True,
            "window_start": "02:00",
            "window_end": "06:00",
        }
    )
    assert norm["weekdays"] == [0, 2, 4]
    # 01:00 UTC == 04:00 Europe/Istanbul -> inside 02:00-06:00
    assert in_window(norm, datetime(2026, 1, 5, 1, 0, tzinfo=UTC)) is True
    # 06:00 UTC == 09:00 Europe/Istanbul -> outside 02:00-06:00
    assert in_window(norm, datetime(2026, 1, 5, 6, 0, tzinfo=UTC)) is False

    due = next_due(norm, datetime(2026, 1, 5, 1, 0, tzinfo=UTC))
    assert due > datetime(2026, 1, 5, 1, 0, tzinfo=UTC)

    with pytest.raises(ValueError):
        normalize_settings({"timezone": "Mars/Olympus"})

    with pytest.raises(ValueError):
        normalize_settings(
            {
                "schedule_mode": "fixed_time",
                "run_time": "12:00",
                "window_enabled": True,
                "window_start": "02:00",
                "window_end": "06:00",
            }
        )
