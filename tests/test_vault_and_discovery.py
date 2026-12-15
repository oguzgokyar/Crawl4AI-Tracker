"""
Vault (Şifreli Kasa), Google/CLIProxyAPI Bağlayıcıları ve Anahtar Kelime Keşif Testleri
Üretim veritabanına veya raporlarına dokunmadan geçici dizin ve mock HTTP kullanır.
"""

import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

ROOT = Path(__file__).resolve().parents[1]


def _bootstrap_package():
    if "seo_rank_tracker" not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            "seo_rank_tracker",
            ROOT / "__init__.py",
            submodule_search_locations=[str(ROOT)],
        )
        mod = importlib.util.module_from_spec(spec)
        sys.modules["seo_rank_tracker"] = mod
        spec.loader.exec_module(mod)


_bootstrap_package()

from seo_rank_tracker import db_storage, google_auth, vault, vault_discovery_routes  # noqa: E402
from seo_rank_tracker.connectors import ga4, google_ads, gsc, llm_client, site_analyzer  # noqa: E402
from seo_rank_tracker.storage import StorageManager  # noqa: E402


class _FakeResp:
    def __init__(self, status=200, json_data=None, text_data=None, headers=None):
        self.status = status
        self._json = json_data
        self._text = text_data if text_data is not None else json.dumps(json_data or {})
        self.headers = headers or {"Content-Type": "application/json"}

    async def json(self, content_type=None):
        return self._json

    async def text(self, errors="replace"):
        return self._text

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


class _FakeSession:
    def __init__(self, responder):
        self._responder = responder

    def get(self, url, **kwargs):
        return self._responder("GET", url, kwargs)

    def post(self, url, **kwargs):
        return self._responder("POST", url, kwargs)

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


class VaultAndDiscoveryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.orig_db_path = db_storage.DB_PATH
        self.orig_sqlite_storage = db_storage.sqlite_storage
        self.orig_vault_manager = vault.vault_manager

        db_storage.DB_PATH = os.path.join(self.tmpdir.name, "test_tracker.db")
        db_storage.init_db()
        test_sqlite = db_storage.SqliteStorage()
        db_storage.sqlite_storage = test_sqlite

        key_path = os.path.join(self.tmpdir.name, ".vault.key")
        test_crypto = vault.VaultCrypto(key_path=key_path)
        test_vm = vault.VaultManager(crypto=test_crypto)
        vault.vault_manager = test_vm
        google_auth.vault_manager = test_vm
        gsc.vault_manager = test_vm
        ga4.vault_manager = test_vm
        google_ads.vault_manager = test_vm
        llm_client.vault_manager = test_vm
        vault_discovery_routes.vault_manager = test_vm
        vault_discovery_routes.sqlite_storage = test_sqlite
        google_auth._token_cache.clear()
        google_auth._oauth_pending_states.clear()

        self.storage = StorageManager(base_dir=os.path.join(self.tmpdir.name, "reports"))

    def tearDown(self):
        db_storage.DB_PATH = self.orig_db_path
        db_storage.sqlite_storage = self.orig_sqlite_storage
        vault.vault_manager = self.orig_vault_manager
        google_auth.vault_manager = self.orig_vault_manager
        gsc.vault_manager = self.orig_vault_manager
        ga4.vault_manager = self.orig_vault_manager
        google_ads.vault_manager = self.orig_vault_manager
        llm_client.vault_manager = self.orig_vault_manager
        vault_discovery_routes.vault_manager = self.orig_vault_manager
        vault_discovery_routes.sqlite_storage = self.orig_sqlite_storage

    def test_vault_encryption_masking_and_secret_preservation(self):
        vm = vault.vault_manager
        created = vm.create_secret(
            name="Test CLIProxy",
            provider="cliproxy",
            payload={
                "base_url": "http://127.0.0.1:8317/v1/",
                "api_key": "sk-secret-value-998877",
                "default_model": "gemini-2.5-flash",
            },
        )
        self.assertEqual(created["summary"]["base_url"], "http://127.0.0.1:8317/v1")
        self.assertNotIn("sk-secret-value-998877", json.dumps(created))
        self.assertIn("••••", created["summary"]["api_key_masked"])

        # Güncellemede maskeli placeholder gönderilirse gerçek anahtar korunmalı
        updated = vm.update_secret(
            created["id"],
            name="Güncel CLIProxy",
            payload={"base_url": "http://127.0.0.1:8317/v1", "api_key": "sk-s••••8877", "default_model": "claude-sonnet"},
        )
        self.assertEqual(updated["name"], "Güncel CLIProxy")
        decrypted = vm.get_secret_decrypted(created["id"])
        self.assertEqual(decrypted["payload"]["api_key"], "sk-secret-value-998877")
        self.assertEqual(decrypted["payload"]["default_model"], "claude-sonnet")

        # Yanlış anahtar ile çözme hatası vermeli
        wrong_crypto = vault.VaultCrypto(master_key="completely-wrong-key")
        row = db_storage.sqlite_storage.get_vault_secret_raw(created["id"])
        with self.assertRaises(ValueError):
            wrong_crypto.decrypt_dict(row["encrypted_payload"])

    def test_service_account_jwt_signing_and_oauth_url(self):
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        pem = private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        ).decode("utf-8")
        jwt_tok = google_auth.create_service_account_jwt(
            {"client_email": "seo@test.iam.gserviceaccount.com", "private_key": pem},
            google_auth.SCOPE_PRESETS["gsc"],
        )
        self.assertEqual(len(jwt_tok.split(".")), 3)

        oauth_sec = vault.vault_manager.create_secret(
            name="Google OAuth",
            provider="google_oauth",
            payload={"client_id": "123456.apps.googleusercontent.com", "client_secret": "GOCSPX-secret"},
        )
        self.assertEqual(oauth_sec["status"], "needs_auth")
        auth_url = google_auth.build_oauth_authorize_url(
            oauth_sec["id"], "http://localhost:8080/api/vault/google/callback"
        )
        self.assertIn("accounts.google.com/o/oauth2/v2/auth", auth_url)
        self.assertEqual(len(google_auth._oauth_pending_states), 1)

    async def test_connectors_and_site_analyzer(self):
        oauth_sec = vault.vault_manager.create_secret(
            name="Google Connected",
            provider="google_oauth",
            payload={"client_id": "cid", "client_secret": "csec", "refresh_token": "1//refresh"},
        )
        ads_sec = vault.vault_manager.create_secret(
            name="Google Ads Linked",
            provider="google_ads",
            payload={"developer_token": "devtok-123456", "oauth_vault_id": oauth_sec["id"]},
        )
        llm_sec = vault.vault_manager.create_secret(
            name="CLIProxy Local",
            provider="cliproxy",
            payload={"base_url": "http://127.0.0.1:8317/v1", "api_key": "cliproxy-key", "default_model": "gemini-2.5-flash"},
        )

        def responder(method, url, kwargs):
            if "oauth2.googleapis.com/token" in url:
                return _FakeResp(200, {"access_token": "ya29.fake", "expires_in": 3600})
            if "searchAnalytics/query" in url:
                return _FakeResp(200, {
                    "rows": [
                        {"keys": ["bioklimatik pergola", "https://ornek.com/pergola"], "clicks": 25, "impressions": 500, "position": 7.2},
                        {"keys": ["bioklimatik pergola", "https://ornek.com/"], "clicks": 5, "impressions": 100, "position": 12.0},
                        {"keys": ["alakasiz dusuk", "https://ornek.com/"], "clicks": 0, "impressions": 2, "position": 2.0},
                    ]
                })
            if ":runReport" in url:
                dim_name = kwargs["json"]["dimensions"][0]["name"]
                if dim_name == "searchTerm":
                    return _FakeResp(200, {"rows": [{"dimensionValues": [{"value": "motorlu tente"}], "metricValues": [{"value": "14"}, {"value": "9"}]}]})
                if dim_name == "landingPagePlusQueryString":
                    return _FakeResp(200, {"rows": [{"dimensionValues": [{"value": "/pergola"}], "metricValues": [{"value": "120"}, {"value": "90"}, {"value": "4"}]}]})
                return _FakeResp(200, {"rows": []})
            if ":generateKeywordIdeas" in url:
                return _FakeResp(200, {
                    "results": [{
                        "text": "bioklimatik pergola fiyatları",
                        "keywordIdeaMetrics": {"avgMonthlySearches": "2400", "competition": "HIGH", "lowTopOfPageBidMicros": "1500000", "highTopOfPageBidMicros": "4200000"},
                    }]
                })
            if "127.0.0.1:8317/v1/chat/completions" in url:
                content = json.dumps({
                    "keywords": [
                        {"keyword": "alüminyum pergola sistemleri", "intent": "commercial", "score": 92, "page_url": "https://ornek.com/", "reason": "Ana ürün"}
                    ]
                })
                return _FakeResp(200, {"choices": [{"message": {"content": f"```json\n{content}\n```"}}]})
            if url.startswith("https://ornek.com"):
                html = "<html><head><title>Örnek Pergola</title><meta name='description' content='Bioklimatik pergola sistemleri'></head><body><main><h1>Bioklimatik Pergola</h1><p>Modern açılır tavan çözümleri.</p></main></body></html>"
                return _FakeResp(200, text_data=html, headers={"Content-Type": "text/html"})
            return _FakeResp(404, {"error": "unhandled"})

        with patch("aiohttp.ClientSession", return_value=_FakeSession(responder)), \
             patch("seo_rank_tracker.connectors.site_analyzer.parse_sitemap_urls", return_value=[]):
            gsc_items = await gsc.fetch_gsc_keywords(oauth_sec["id"], "sc-domain:ornek.com", min_impressions=5, filter_mode="opportunities")
            self.assertEqual(len(gsc_items), 1)
            self.assertEqual(gsc_items[0].keyword, "bioklimatik pergola")
            self.assertEqual(gsc_items[0].clicks, 30)
            self.assertEqual(gsc_items[0].impressions, 600)

            ga4_res = await ga4.fetch_ga4_insights(oauth_sec["id"], "123456")
            self.assertEqual(ga4_res["keywords"][0].keyword, "motorlu tente")
            self.assertEqual(ga4_res["top_landing_pages"][0]["path"], "/pergola")

            ads_items = await google_ads.generate_keyword_ideas(ads_sec["id"], "123-456-7890", domain_url="ornek.com")
            self.assertEqual(ads_items[0].search_volume, 2400)
            self.assertEqual(ads_items[0].cpc_low, 1.5)

            llm_res = await site_analyzer.analyze_site_with_llm(llm_sec["id"], "ornek.com", max_pages=3)
            self.assertEqual(llm_res["pages_scanned"], 1)
            self.assertEqual(llm_res["keywords"][0].keyword, "alüminyum pergola sistemleri")

    async def test_http_routes_vault_integration_and_keyword_apply(self):
        app = web.Application()
        app[vault_discovery_routes.STORAGE_KEY] = self.storage
        vault_discovery_routes.setup_vault_and_discovery(app)
        self.storage.create_project("ornek.com", ["mevcut kelime"])

        async with TestClient(TestServer(app)) as client:
            r = await client.post("/api/vault/secrets", json={
                "name": "CLIProxy Lokal",
                "provider": "cliproxy",
                "payload": {"base_url": "http://127.0.0.1:8317/v1", "api_key": "secret-123456"},
            })
            self.assertEqual(r.status, 200)
            sec_id = (await r.json())["secret"]["id"]

            r = await client.post("/api/integrations/ornek.com", json={
                "llm_vault_id": sec_id,
                "llm_model": "gemini-2.5-flash",
            })
            self.assertEqual(r.status, 200)
            self.assertEqual((await r.json())["integration"]["llm_vault_id"], sec_id)

            db_storage.sqlite_storage.save_keyword_discoveries("ornek.com", "gsc", [
                {"keyword": "yeni aday kelime", "impressions": 120, "clicks": 10},
                {"keyword": "istenmeyen marka", "impressions": 50, "clicks": 0},
                {"keyword": "mevcut kelime", "impressions": 200, "clicks": 30},
            ])

            r = await client.get("/api/keywords/ornek.com/discoveries")
            rows = (await r.json())["discoveries"]
            by_kw = {x["keyword"]: x for x in rows}
            self.assertEqual(by_kw["yeni aday kelime"]["pool_state"], "new")
            self.assertEqual(by_kw["mevcut kelime"]["pool_state"], "active")

            # Aktif havuza ekle
            r = await client.post("/api/keywords/ornek.com/discover/apply", json={
                "action": "add",
                "keywords": ["yeni aday kelime"],
            })
            self.assertEqual(r.status, 200)
            self.assertIn("yeni aday kelime", self.storage.get_keywords("ornek.com"))

            # Hariç tutulanlara gönder
            r = await client.post("/api/keywords/ornek.com/discover/apply", json={
                "action": "exclude",
                "keywords": ["istenmeyen marka"],
            })
            self.assertEqual(r.status, 200)
            self.assertIn("istenmeyen marka", self.storage.get_excluded_keywords("ornek.com"))

            # Google Custom Search API Pool endpoint testi
            r = await client.post("/api/settings/google-keys", json={"name": "K1", "api_key": "AIzaTest12345", "cx": "cx123"})
            self.assertEqual(r.status, 200)
            r = await client.get("/api/settings/google-keys")
            keys_data = await r.json()
            self.assertEqual(keys_data["total_keys"], 1)
            self.assertNotIn("AIzaTest12345", json.dumps(keys_data))

    def test_dashboard_template_js_and_keyword_pool_elements(self):
        html = (ROOT / "templates" / "dashboard.html").read_text(encoding="utf-8")
        scripts = "\n".join(re.findall(r"<script(?:\s[^>]*)?>([\s\S]*?)</script>", html))
        res = subprocess.run(["node", "--check"], input=scripts, text=True, capture_output=True)
        self.assertEqual(res.returncode, 0, res.stderr)

        for elem_id in [
            "view-keywords",
            "discoveryConnectionBadges",
            "disc-panel-gsc",
            "disc-panel-google_ads",
            "disc-panel-ga4",
            "disc-panel-llm",
            "discoveriesTableBody",
            "vaultIntegrationModal",
            "vaultSecretForm",
        ]:
            self.assertIn(f'id="{elem_id}"', html)
