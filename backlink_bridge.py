"""
Backlink Pilot Köprüsü - Node.js otomasyon motorunu Python SEO Tracker ile bağlar
"""

import os
import sys
import yaml
import json
import asyncio
import subprocess
from datetime import datetime
from typing import List, Dict, Any, Optional

from .browser_runtime import DATA_DIR

BACKLINK_PILOT_DIR = os.environ.get("BACKLINK_PILOT_DIR") or os.path.join(DATA_DIR, "backlink-pilot")
TARGETS_YAML_PATH = os.path.join(BACKLINK_PILOT_DIR, "targets.yaml")
CONFIG_YAML_PATH = os.path.join(BACKLINK_PILOT_DIR, "config.yaml")
SCREENSHOTS_DIR = os.path.join(BACKLINK_PILOT_DIR, "screenshots")

def load_targets_catalog() -> List[Dict[str, Any]]:
    """targets.yaml dosyasını okur ve kategorilere göre hedefleri döner."""
    if not os.path.exists(TARGETS_YAML_PATH):
        return []

    try:
        with open(TARGETS_YAML_PATH, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)

        flat_targets = []
        for category_key, items in (data or {}).items():
            cat_name = category_key.replace("_", " ").title()
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict):
                        # Durum filtresi: dead olanları atla
                        if item.get("status") == "dead":
                            continue
                        item["category"] = cat_name
                        item["category_key"] = category_key
                        flat_targets.append(item)
        return flat_targets
    except Exception as e:
        print(f"[BacklinkPilot Bridge] Targets okuma hatası: {e}")
        return []

def write_product_config(profile: Dict[str, Any]) -> str:
    """Belirli bir domain profili için config.yaml oluşturur/günceller."""
    clean_domain = profile.get("domain", "").strip()
    name = profile.get("name", clean_domain)
    url = profile.get("url", f"https://{clean_domain}")
    desc = profile.get("description", f"{name} web sitesi")
    long_desc = profile.get("long_description", desc)
    email = profile.get("email", f"info@{clean_domain}")
    cats = profile.get("categories", ["business", "services"])

    cfg = {
        "product": {
            "name": name,
            "url": url,
            "description": desc[:160],
            "long_description": long_desc,
            "email": email,
            "categories": cats if isinstance(cats, list) else [cats],
            "pricing": "free"
        },
        "browser": {
            "engine": "playwright",
            "headless": True,
            "slow_mo": 100,
            "timeout": 35000,
            "screenshot_dir": SCREENSHOTS_DIR,
            **({"executablePath": os.environ["BACKLINK_CHROME_PATH"]} if os.environ.get("BACKLINK_CHROME_PATH") else {}),
        },
        "utm": {
            "enabled": False,
            "base_url": url
        },
        "pacing": {
            "min_interval_ms": 10000,
            "same_site_interval_ms": 3600000
        }
    }

    os.makedirs(BACKLINK_PILOT_DIR, exist_ok=True)
    with open(CONFIG_YAML_PATH, "w", encoding="utf-8") as f:
        yaml.dump(cfg, f, allow_unicode=True, default_flow_style=False)

    return CONFIG_YAML_PATH

def execute_single_submission(domain: str, target_name: str, target_url: str, profile: Dict[str, Any]) -> Dict[str, Any]:
    """Node.js backlink-pilot CLI'sini senkron çalıştırıp form gönderir."""
    if not os.path.isdir(BACKLINK_PILOT_DIR) or not os.path.isfile(os.path.join(BACKLINK_PILOT_DIR, "src", "cli.js")):
        return {
            "domain": domain,
            "site_name": target_name,
            "target_url": target_url,
            "status": "failed",
            "status_text": "Backlink Pilot aracı kurulu değil (BACKLINK_PILOT_DIR yapılandırılmadı)",
            "screenshot_path": None,
            "response_notes": f"Bulunamadı: {BACKLINK_PILOT_DIR}",
            "exit_code": 1
        }

    # 1. Config'i yaz
    write_product_config(profile)

    # 2. Komut hazırla
    cmd = ["node", "src/cli.js", "submit", target_url, "--engine", "playwright"]
    env = dict(os.environ)
    if os.environ.get("BACKLINK_CHROME_PATH"):
        env["AGENT_BROWSER_EXECUTABLE_PATH"] = os.environ["BACKLINK_CHROME_PATH"]

    start_time = datetime.now()
    try:
        proc = subprocess.run(
            cmd,
            cwd=BACKLINK_PILOT_DIR,
            capture_output=True,
            text=True,
            timeout=90,
            env=env
        )
        stdout = proc.stdout or ""
        stderr = proc.stderr or ""
        output = stdout + "\n" + stderr

        # Çıktı analizi
        status = "failed"
        status_text = "Başarısız"

        out_lower = output.lower()
        if "submitted successfully" in out_lower or "success" in out_lower or "form submitted" in out_lower:
            status = "success"
            status_text = "Başarılı - Dizin formuna kaydedildi"
        elif "redirected to login" in out_lower or "login required" in out_lower or "requires account" in out_lower:
            status = "manual"
            status_text = "Kullanıcı Girişi / Üyelik Gerektiriyor"
        elif "captcha" in out_lower or "turnstile" in out_lower:
            status = "captcha"
            status_text = "CAPTCHA Koruması Tespit Edildi"
        elif "no recognizable form fields" in out_lower:
            status = "failed"
            status_text = "Form alanı otomatik algılanamadı"
        elif proc.returncode == 0:
            status = "success"
            status_text = "İşlem hatasız tamamlandı"
        else:
            status_text = f"Hata Kodu {proc.returncode}"

        # Ekran görüntüsü arayalım
        screenshot_file = None
        if os.path.exists(SCREENSHOTS_DIR):
            for f in sorted(os.listdir(SCREENSHOTS_DIR), reverse=True):
                if f.endswith(".png"):
                    screenshot_file = f"/backlink-screenshots/{f}"
                    break

        return {
            "domain": domain,
            "site_name": target_name,
            "target_url": target_url,
            "status": status,
            "status_text": status_text,
            "screenshot_path": screenshot_file,
            "response_notes": output[-800:] if len(output) > 800 else output,
            "exit_code": proc.returncode
        }

    except subprocess.TimeoutExpired:
        return {
            "domain": domain,
            "site_name": target_name,
            "target_url": target_url,
            "status": "failed",
            "status_text": "Zaman Aşımı (90 sn sınırını aştı)",
            "screenshot_path": None,
            "response_notes": "Sunucu yanıt vermedi veya form yüklenmesi çok uzun sürdü.",
            "exit_code": 124
        }
    except Exception as e:
        return {
            "domain": domain,
            "site_name": target_name,
            "target_url": target_url,
            "status": "failed",
            "status_text": f"Hata: {str(e)}",
            "screenshot_path": None,
            "response_notes": str(e),
            "exit_code": 1
        }
