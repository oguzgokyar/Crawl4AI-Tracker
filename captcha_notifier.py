#!/usr/bin/env python3
"""
Google CAPTCHA Telegram Bildirici (Opsiyonel, Ortam Değişkeni Tabanlı)
----------------------------------------------------------------------
CAPTCHA tespit edildiğinde .env veya ortam değişkenlerinde TELEGRAM_BOT_TOKEN
ve TELEGRAM_CHAT_ID (veya TELEGRAM_ALLOWED_USERS) tanımlıysa Telegram'a bildirim gönderir.
"""

import os
import sys
import json
import time
import urllib.request
import urllib.parse

from .browser_runtime import DATA_DIR, PROJECT_DIR

ENV_FILE = os.environ.get("SEO_ENV_FILE") or os.path.join(PROJECT_DIR, ".env")
STATE_FILE = os.path.join(DATA_DIR, "google_session_state.json")


def _get_env_vars():
    env_vars = {}
    if ENV_FILE and os.path.exists(ENV_FILE):
        try:
            with open(ENV_FILE, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        k, v = line.split("=", 1)
                        env_vars[k.strip()] = v.strip().strip('"').strip("'")
        except Exception:
            pass
    return env_vars


def _get_telegram_config():
    env_vars = _get_env_vars()
    token = os.environ.get("TELEGRAM_BOT_TOKEN") or env_vars.get("TELEGRAM_BOT_TOKEN", "")
    raw_chat = (
        os.environ.get("TELEGRAM_CHAT_ID")
        or env_vars.get("TELEGRAM_CHAT_ID")
        or os.environ.get("TELEGRAM_ALLOWED_USERS")
        or env_vars.get("TELEGRAM_ALLOWED_USERS")
        or ""
    )
    chat_id = raw_chat.split(",")[0].strip() if raw_chat else ""
    novnc_url = os.environ.get("SEO_NOVNC_URL") or env_vars.get("SEO_NOVNC_URL", "")
    return token.strip(), chat_id, novnc_url.strip()


def send_captcha_alert(keyword: str = "", engine: str = "Google"):
    """CAPTCHA uyarısı gönder (yalnızca Telegram yapılandırılmışsa)."""
    token, chat_id, novnc_url = _get_telegram_config()
    if not token or not chat_id:
        return False

    kw_line = f"\n🔑 <b>Anahtar kelime:</b> <code>{keyword}</code>" if keyword else ""
    link_line = f'\n\n🔗 <a href="{novnc_url}">Doğrulama Ekranını Aç →</a>' if novnc_url else ""
    msg = (
        f"🚨 <b>Google CAPTCHA Engeli!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"⚙️ <b>Motor:</b> {engine}{kw_line}\n"
        f"⏰ <b>Zaman:</b> {time.strftime('%H:%M:%S')}\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"Panelden doğrulama tarayıcısını açıp CAPTCHA'yı çözdükten sonra taramayı devam ettirebilirsiniz.{link_line}"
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
    token, chat_id, _ = _get_telegram_config()
    if not token or not chat_id:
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
