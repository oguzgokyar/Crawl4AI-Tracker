"""Browser runtime selection: server (shared CDP lifecycle) vs embedded Crawl4AI Chromium."""
import importlib
import os
import subprocess
import sys
import textwrap

PARENT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _probe(env_overrides, code):
    env = dict(os.environ, PYTHONPATH=PARENT, **env_overrides)
    out = subprocess.run([sys.executable, "-c", textwrap.dedent(code)], env=env,
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return out.stdout.strip().splitlines()[-1]


def test_embedded_mode_when_no_shared_scripts(tmp_path):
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
    assert line == "OK embedded"


def test_forced_embedded_ignores_shared_scripts(tmp_path):
    shared = tmp_path / "scripts"
    shared.mkdir()
    (shared / "browser_lifecycle.py").write_text("raise RuntimeError('must not import')\n")
    line = _probe(
        {"SEO_SHARED_SCRIPTS_DIR": str(shared), "SEO_DATA_DIR": str(tmp_path), "SEO_BROWSER_MODE": "embedded"},
        "from seo_rank_tracker import browser_runtime as b; print(b.MODE)",
    )
    assert line == "embedded"


def test_server_mode_uses_shared_lifecycle(tmp_path):
    shared = tmp_path / "scripts"
    shared.mkdir()
    (shared / "browser_lifecycle.py").write_text(textwrap.dedent("""
        class _L:
            profile = '/srv/profile'; url = 'http://127.0.0.1:9223'; vnc_port = 5902
        SEO = _L()
    """))
    line = _probe(
        {"SEO_SHARED_SCRIPTS_DIR": str(shared), "SEO_BROWSER_MODE": ""},
        "from seo_rank_tracker import browser_runtime as b; print(b.MODE, b.SEO.profile)",
    )
    assert line == "server /srv/profile"


def test_dangling_or_wrong_build_browsers_path_is_ignored(tmp_path):
    bad = tmp_path / "pw"
    (bad / "chromium-0").mkdir(parents=True)
    line = _probe(
        {"PLAYWRIGHT_BROWSERS_PATH": str(bad), "SEO_SHARED_BROWSERS_DIR": str(tmp_path / "none"),
         "SEO_SHARED_SCRIPTS_DIR": str(tmp_path / "missing")},
        "from seo_rank_tracker import browser_runtime as b; print(b._has_chromium(%r))" % str(bad),
    )
    assert line == "False"


def test_scan_progress_defines_total_combos():
    source = open(os.path.join(PARENT, "seo_rank_tracker", "dashboard.py"), encoding="utf-8").read()
    assert "total_combos = len(combos)" in source
