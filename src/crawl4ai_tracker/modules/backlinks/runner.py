"""Backlink Pilot CLI runner & targets catalog loader."""

from __future__ import annotations

import os
import subprocess
from typing import Any

import yaml

from ...adapters.browser.runtime import DATA_DIR

BACKLINK_PILOT_DIR = os.environ.get("BACKLINK_PILOT_DIR") or os.path.join(DATA_DIR, "backlink-pilot")
TARGETS_YAML_PATH = os.path.join(BACKLINK_PILOT_DIR, "targets.yaml")
CONFIG_YAML_PATH = os.path.join(BACKLINK_PILOT_DIR, "config.yaml")
SCREENSHOTS_DIR = os.path.join(BACKLINK_PILOT_DIR, "screenshots")


def load_targets_catalog() -> list[dict[str, Any]]:
    if not os.path.exists(TARGETS_YAML_PATH):
        return []
    try:
        with open(TARGETS_YAML_PATH, encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
        targets: list[dict[str, Any]] = []
        for cat_key, items in (data or {}).items():
            cat_name = str(cat_key).replace("_", " ").title()
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict) and item.get("status") != "dead":
                        targets.append({**item, "category": cat_name, "category_key": cat_key})
        return targets
    except Exception:
        return []


def execute_single_submission(
    domain: str, target_name: str, target_url: str, profile: dict[str, Any]
) -> dict[str, Any]:
    if not os.path.isdir(BACKLINK_PILOT_DIR) or not os.path.isfile(
        os.path.join(BACKLINK_PILOT_DIR, "src", "cli.js")
    ):
        return {
            "domain": domain,
            "site_name": target_name,
            "target_url": target_url,
            "status": "failed",
            "status_text": "Backlink Pilot aracı kurulu değil (BACKLINK_PILOT_DIR yapılandırılmadı)",
            "screenshot_path": None,
            "response_notes": f"Bulunamadı: {BACKLINK_PILOT_DIR}",
        }

    cfg = {
        "product": {
            "name": profile.get("name", domain),
            "url": profile.get("url", f"https://{domain}"),
            "description": str(profile.get("description", ""))[:160],
            "long_description": profile.get("long_description", ""),
            "email": profile.get("email", f"info@{domain}"),
            "categories": profile.get("categories", ["business"]),
            "pricing": "free",
        },
        "browser": {
            "engine": "playwright",
            "headless": True,
            "slow_mo": 100,
            "timeout": 35000,
            "screenshot_dir": SCREENSHOTS_DIR,
        },
        "utm": {"enabled": False, "base_url": profile.get("url", f"https://{domain}")},
        "pacing": {"min_interval_ms": 10000, "same_site_interval_ms": 3600000},
    }
    os.makedirs(BACKLINK_PILOT_DIR, exist_ok=True)
    with open(CONFIG_YAML_PATH, "w", encoding="utf-8") as fh:
        yaml.dump(cfg, fh, allow_unicode=True, default_flow_style=False)

    try:
        proc = subprocess.run(
            ["node", "src/cli.js", "submit", target_url, "--engine", "playwright"],
            cwd=BACKLINK_PILOT_DIR,
            capture_output=True,
            text=True,
            timeout=90,
        )
        output = (proc.stdout or "") + "\n" + (proc.stderr or "")
        low = output.lower()
        if any(k in low for k in ("submitted successfully", "success", "form submitted")):
            status, text = "success", "Başarılı — Dizin formuna kaydedildi"
        elif any(k in low for k in ("redirected to login", "login required", "requires account")):
            status, text = "manual", "Kullanıcı Girişi / Üyelik Gerektiriyor"
        elif "captcha" in low or "turnstile" in low:
            status, text = "captcha", "CAPTCHA Koruması Tespit Edildi"
        elif proc.returncode == 0:
            status, text = "success", "İşlem tamamlandı"
        else:
            status, text = "failed", f"Hata Kodu {proc.returncode}"

        screenshot = None
        if os.path.exists(SCREENSHOTS_DIR):
            pngs = sorted((f for f in os.listdir(SCREENSHOTS_DIR) if f.endswith(".png")), reverse=True)
            if pngs:
                screenshot = f"/api/v1/backlinks/screenshots/{pngs[0]}"

        return {
            "domain": domain,
            "site_name": target_name,
            "target_url": target_url,
            "status": status,
            "status_text": text,
            "screenshot_path": screenshot,
            "response_notes": output[-800:],
        }
    except subprocess.TimeoutExpired:
        return {
            "domain": domain,
            "site_name": target_name,
            "target_url": target_url,
            "status": "failed",
            "status_text": "Zaman Aşımı (90 sn)",
            "screenshot_path": None,
            "response_notes": "Timeout",
        }
    except Exception as exc:
        return {
            "domain": domain,
            "site_name": target_name,
            "target_url": target_url,
            "status": "failed",
            "status_text": f"Hata: {exc}",
            "screenshot_path": None,
            "response_notes": str(exc),
        }
