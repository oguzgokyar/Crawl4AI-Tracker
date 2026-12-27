"""Browser runtime selection: server (shared CDP lifecycle) vs embedded Crawl4AI Chromium."""
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PARENT = os.path.dirname(PROJECT_DIR)

_BOOTSTRAP = f"""
import importlib.util, os, sys
_proj = {PROJECT_DIR!r}
if "seo_rank_tracker" not in sys.modules:
    _spec = importlib.util.spec_from_file_location(
        "seo_rank_tracker", os.path.join(_proj, "__init__.py"), submodule_search_locations=[_proj]
    )
    _mod = importlib.util.module_from_spec(_spec)
    sys.modules["seo_rank_tracker"] = _mod
    _spec.loader.exec_module(_mod)
"""


def _probe(env_overrides, code):
    env = dict(os.environ, PYTHONPATH=PARENT, PYTHONIOENCODING="utf-8", **env_overrides)
    out = subprocess.run([sys.executable, "-c", _BOOTSTRAP + "\n" + textwrap.dedent(code)], env=env,
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return out.stdout.strip().splitlines()[-1]


class BrowserRuntimeTests(unittest.TestCase):
    def test_embedded_mode_when_no_shared_scripts(self):
        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            line = _probe(
                {"SEO_SHARED_SCRIPTS_DIR": str(tmp_path / "missing"), "SEO_DATA_DIR": str(tmp_path), "SEO_BROWSER_MODE": ""},
                """
                from seo_rank_tracker import browser_runtime as b, cdp_browser, tracker
                assert b.MODE == "embedded"
                assert cdp_browser.is_cdp_available() is False
                assert cdp_browser.ensure_cdp_chrome() is False
                assert tracker.CHROME_PROFILE_SEO.startswith(%r)
                with b.SEO.job():
                    pass
                print("OK", b.MODE)
                """ % str(tmp_path),
            )
            self.assertEqual(line, "OK embedded")

    def test_forced_embedded_ignores_shared_scripts(self):
        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            shared = tmp_path / "scripts"
            shared.mkdir()
            (shared / "browser_lifecycle.py").write_text("raise RuntimeError('must not import')\n", encoding="utf-8")
            line = _probe(
                {"SEO_SHARED_SCRIPTS_DIR": str(shared), "SEO_DATA_DIR": str(tmp_path), "SEO_BROWSER_MODE": "embedded"},
                "from seo_rank_tracker import browser_runtime as b; print(b.MODE)",
            )
            self.assertEqual(line, "embedded")

    def test_server_mode_uses_shared_lifecycle(self):
        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            shared = tmp_path / "scripts"
            shared.mkdir()
            (shared / "browser_lifecycle.py").write_text(textwrap.dedent("""
                class _L:
                    profile = '/srv/profile'; url = 'http://127.0.0.1:9223'; vnc_port = 5902
                SEO = _L()
            """), encoding="utf-8")
            line = _probe(
                {"SEO_SHARED_SCRIPTS_DIR": str(shared), "SEO_BROWSER_MODE": ""},
                "from seo_rank_tracker import browser_runtime as b; print(b.MODE, b.SEO.profile)",
            )
            self.assertEqual(line, "server /srv/profile")

    def test_dangling_or_wrong_build_browsers_path_is_ignored(self):
        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            bad = tmp_path / "pw"
            (bad / "chromium-0").mkdir(parents=True)
            line = _probe(
                {"PLAYWRIGHT_BROWSERS_PATH": str(bad), "SEO_SHARED_BROWSERS_DIR": str(tmp_path / "none"),
                 "SEO_SHARED_SCRIPTS_DIR": str(tmp_path / "missing")},
                "from seo_rank_tracker import browser_runtime as b; print(b._has_chromium(%r))" % str(bad),
            )
            self.assertEqual(line, "False")

    def test_scan_progress_defines_total_combos(self):
        source = open(os.path.join(PROJECT_DIR, "dashboard.py"), encoding="utf-8").read()
        self.assertIn("total_combos = len(combos)", source)
