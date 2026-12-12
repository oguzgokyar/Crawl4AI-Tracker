#!/usr/bin/env python3
"""
Google CAPTCHA Telegram Bildirici
-----------------------------------
CAPTCHA tespit edildiğinde Telegram'a bildirim gönderir.
Dashboard'dan da çağrılabilir: POST /api/google/notify-captcha
"""

import os
import sys
import json
import time
import urllib.request
import urllib.parse

NOVNC_URL = "http://43.131.47.253:8080/novnc/vnc_auto.html?path=novnc/websockify%3Fservice%3Dseo"
ENV_FILE = "/opt/data/.env"
STATE_FILE = "/tmp/google_session_state.json"


def _get_telegram_config():
    env_vars = {}
    if os.path.exists(ENV_FILE):
        with open(ENV_FILE) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    env_vars[k.strip()] = v.strip().strip('"').strip("'")
    token = env_vars.get("TELEGRAM_BOT_TOKEN") or os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = env_vars.get("TELEGRAM_ALLOWED_USERS", "6970405468").split(",")[0].strip()
    return token, chat_id


def send_captcha_alert(keyword: str = "", engine: str = "Google"):
    """CAPTCHA uyarısı gönder."""
    token, chat_id = _get_telegram_config()
    if not token:
        print("[Notifier] Telegram token bulunamadı.", file=sys.stderr)
        return False

    kw_line = f"\n🔑 <b>Anahtar kelime:</b> <code>{keyword}</code>" if keyword else ""
    msg = (
        f"🚨 <b>Google CAPTCHA Engeli!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"⚙️ <b>Motor:</b> {engine}{kw_line}\n"
        f"⏰ <b>Zaman:</b> {time.strftime('%H:%M:%S')}\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📋 <b>Yapılacak:</b>\n"
        f"1️⃣ noVNC'ye bağlan\n"
        f"2️⃣ Chromium açılacak (otomatik)\n"
        f"3️⃣ Google CAPTCHA'yı çöz\n"
        f"4️⃣ Tarayıcıyı kapat — tarama otomatik devam eder\n\n"
        f"🔗 <a href=\"{NOVNC_URL}\">noVNC'yi Aç →</a>"
    )

    payload = urllib.parse.urlencode({
        "chat_id": chat_id,
        "text": msg,
        "parse_mode": "HTML",
        "disable_web_page_preview": "true",
    }).encode("utf-8")

    try:
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data=payload,
            method="POST"
        )
        with urllib.request.urlopen(req, timeout=15) as r:
            res = json.loads(r.read().decode())
            ok = res.get("ok", False)
            print(f"[Notifier] Telegram: {'✅ gönderildi' if ok else '❌ hata'}")
            return ok
    except Exception as e:
        print(f"[Notifier] Telegram hata: {e}", file=sys.stderr)
        return False


def send_resolved_alert():
    """CAPTCHA çözüldü bildirimi."""
    token, chat_id = _get_telegram_config()
    if not token:
        return False

    msg = (
        f"✅ <b>Google CAPTCHA Çözüldü!</b>\n"
        f"Tarama otomatik olarak devam ediyor.\n"
        f"⏰ {time.strftime('%H:%M:%S')}"
    )

    payload = urllib.parse.urlencode({
        "chat_id": chat_id,
        "text": msg,
        "parse_mode": "HTML",
    }).encode("utf-8")

    try:
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data=payload,
            method="POST"
        )
        with urllib.request.urlopen(req, timeout=15) as r:
            res = json.loads(r.read().decode())
            return res.get("ok", False)
    except Exception:
        return False


if __name__ == "__main__":
    # Test: python3 captcha_notifier.py "bioklimatik pergola"
    kw = sys.argv[1] if len(sys.argv) > 1 else ""
    send_captcha_alert(kw)
