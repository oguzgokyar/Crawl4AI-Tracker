"""Standalone portability, recursion fix, domain matching, pagination, and API pool tests."""
import asyncio
import importlib.util
import json
import os
import pathlib
import sys
import tempfile
import unittest
from unittest.mock import patch

PROJECT_DIR = pathlib.Path(__file__).resolve().parents[1]
if "seo_rank_tracker" not in sys.modules:
    spec = importlib.util.spec_from_file_location(
        "seo_rank_tracker", str(PROJECT_DIR / "__init__.py"), submodule_search_locations=[str(PROJECT_DIR)]
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules["seo_rank_tracker"] = mod
    spec.loader.exec_module(mod)


class StorageRecursionTests(unittest.TestCase):
    def test_empty_keywords_txt_never_recurses(self):
        from seo_rank_tracker.storage import StorageManager
        from seo_rank_tracker.engines.base import KeywordRankResult

        with tempfile.TemporaryDirectory() as td, \
             patch("seo_rank_tracker.storage.sqlite_storage.get_keywords", return_value=[]), \
             patch("seo_rank_tracker.storage.sqlite_storage.record_scan_results", return_value=None):
            sm = StorageManager(td)
            dom_dir = pathlib.Path(sm.get_domain_dir("empty-test.example"))
            (dom_dir / "keywords.txt").write_text("\n", encoding="utf-8")
            (dom_dir / "current_rankings.json").write_text(
                json.dumps({"domain": "empty-test.example", "rankings": []}), encoding="utf-8"
            )
            self.assertEqual(sm.get_keywords("empty-test.example"), [])
            prev = sm.load_previous_data("empty-test.example")
            self.assertEqual(prev.get("rankings"), [])
            saved = sm.save_run_results(
                domain="empty-test.example",
                engine_name="google",
                device="desktop",
                location="tr",
                language="tr",
                results=[
                    KeywordRankResult(
                        keyword="beton panel",
                        engine="google",
                        found=True,
                        rank=4,
                        url="https://empty-test.example/beton-panel",
                        title="Empty Test Beton Panel",
                        top_competitors=[],
                        total_results_checked=20,
                    )
                ],
                max_rank=30,
            )
            self.assertTrue(os.path.exists(saved["json"]))
            reloaded = sm.load_previous_data("empty-test.example")
            self.assertEqual(len(reloaded["rankings"]), 1)
            self.assertEqual(reloaded["rankings"][0]["rank"], 4)


class EngineAccuracyAndPaginationTests(unittest.TestCase):
    def test_domain_matching_avoids_false_positives(self):
        from seo_rank_tracker.engines.base import BaseEngine, SearchResultItem
        from seo_rank_tracker.engines.google import GoogleEngine

        self.assertTrue(BaseEngine.domains_match("betonax.com", "betonax.com"))
        self.assertTrue(BaseEngine.domains_match("www.betonax.com", "https://betonax.com/urunler"))
        self.assertTrue(BaseEngine.domains_match("blog.betonax.com", "betonax.com"))
        self.assertFalse(BaseEngine.domains_match("ax.com", "betonax.com"))
        self.assertFalse(BaseEngine.domains_match("notbetonax.com", "betonax.com"))
        self.assertFalse(BaseEngine.domains_match("betonax.com.tr", "betonax.com"))

        eng = GoogleEngine()
        items = [
            SearchResultItem(rank=1, title="AX", domain="ax.com", url="https://ax.com"),
            SearchResultItem(rank=2, title="Not", domain="notbetonax.com", url="https://notbetonax.com"),
            SearchResultItem(rank=3, title="Real", domain="betonax.com", url="https://betonax.com/panel"),
        ]
        ev = eng.evaluate_target_domain("beton panel", "betonax.com", items, max_rank=30)
        self.assertTrue(ev.found)
        self.assertEqual(ev.rank, 3)

    def test_serp_features_ignore_google_top_nav_chrome(self):
        from seo_rank_tracker.engines.google import GoogleEngine

        fake_google_html = """
        <html><body>
          <div id="top_nav">
            <a href="https://maps.google.com">Haritalar</a>
            <a href="/search?tbm=isch">Görseller</a>
          </div>
          <div id="rso">
            <div class="tF2Cxc"><div class="yuRUbf">
              <a href="https://betonax.com/"><h3>Betonax</h3><cite>https://betonax.com</cite></a>
            </div></div>
          </div>
        </body></html>
        """
        eng = GoogleEngine()
        feat = eng.detect_serp_features(fake_google_html, "betonax.com", [])
        self.assertFalse(feat.maps)
        self.assertFalse(feat.images_pack)
        self.assertEqual(feat.social_profiles, [])

    def test_pagination_urls_across_engines(self):
        from seo_rank_tracker.engines import get_engine

        g1 = get_engine("google").build_search_url("beton panel", location="tr", language="tr", page=1)
        g2 = get_engine("google").build_search_url("beton panel", location="tr", language="tr", page=2)
        self.assertTrue(g1.startswith("https://www.google.com/search?"))
        self.assertIn("gl=tr", g1)
        self.assertNotIn("&num=", g1)
        self.assertNotIn("&start=", g1)
        self.assertIn("&start=10", g2)
        self.assertIn("&first=11", get_engine("bing").build_search_url("beton panel", page=2))
        self.assertIn("&p=1", get_engine("yandex").build_search_url("beton panel", page=2))
        self.assertIn("&s=10", get_engine("duckduckgo").build_search_url("beton panel", page=2))


class TrackerHeadersAndApiPoolTests(unittest.TestCase):
    def test_google_embedded_config_omits_cors_breaking_ip_headers(self):
        from seo_rank_tracker.engines import get_engine
        from seo_rank_tracker.tracker import SeoRankTracker

        t = SeoRankTracker(engine=get_engine("google"), domain="betonax.com", keywords=["beton panel"], location="tr")
        cfg = t._create_browser_config()
        headers = cfg.headers or {}
        self.assertNotIn("X-Real-IP", headers)
        self.assertNotIn("X-Forwarded-For", headers)
        self.assertNotIn("Client-IP", headers)
        self.assertNotIn("Chrome/128", cfg.user_agent or "")
        self.assertIn("--disable-blink-features=AutomationControlled", cfg.extra_args or [])

    def test_google_api_pool_serves_scan_without_launching_browser(self):
        from seo_rank_tracker.engines import get_engine
        from seo_rank_tracker.engines.base import SearchResultItem
        from seo_rank_tracker.tracker import SeoRankTracker

        fake_items = [
            SearchResultItem(rank=1, title="Comp", domain="comp.com", url="https://comp.com"),
            SearchResultItem(rank=2, title="Betonax", domain="betonax.com", url="https://betonax.com/panel"),
        ]
        t = SeoRankTracker(engine=get_engine("google"), domain="betonax.com", keywords=["beton panel"], delay_seconds=0)
        with patch("seo_rank_tracker.db_storage.sqlite_storage.get_next_available_google_key", return_value={"id": 1, "api_key": "k", "cx": "c"}), \
             patch("seo_rank_tracker.google_api_pool.GoogleCustomSearchEngine.search", return_value=fake_items), \
             patch("seo_rank_tracker.tracker.AsyncWebCrawler", side_effect=AssertionError("Browser must not launch when API pool succeeds")):
            results = asyncio.run(t.run_scan())
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0].found)
        self.assertEqual(results[0].rank, 2)


class StandaloneDashboardIsolationTests(unittest.TestCase):
    def test_legacy_vps_routes_not_mounted_by_default(self):
        from seo_rank_tracker import dashboard

        with patch.dict(os.environ, {"SEO_ENABLE_LEGACY_HOST_BRIDGES": "0"}, clear=False):
            app = dashboard.create_app()
        paths = {r.resource.canonical for r in app.router.routes() if r.resource}
        self.assertIn("/api/system/info", paths)
        self.assertIn("/api/google/captcha-status", paths)
        self.assertIn("/api/google/captcha-launch", paths)
        self.assertNotIn("/files", paths)
        self.assertNotIn("/growth", paths)
        self.assertNotIn("/meeting", paths)
        self.assertNotIn("/disk", paths)
