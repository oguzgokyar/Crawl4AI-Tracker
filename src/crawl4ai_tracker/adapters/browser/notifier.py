"""Optional Telegram notifications for Google CAPTCHA pause/resolve events."""

from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request

from ...core.config import get_settings


def _telegram_config() -> tuple[str, str, str]:
    settings = get_settings()
    token = settings.telegram_bot_token.strip()
    raw_chat = settings.telegram_allowed_users.strip()
    chat_id = raw_chat.split(",")[0].strip() if raw_chat else ""
    return token, chat_id, settings.novnc_url.strip()


def send_captcha_alert(keyword: str = "", engine: str = "Google") -> bool:
    token, chat_id, novnc_url = _telegram_config()
    if not token or not chat_id:
        return False

    kw_line = f"\n🔑 <b>Anahtar kelime:</b> <code>{keyword}</code>" if keyword else ""
    link_line = f'\n\n🔗 <a href="{novnc_url}">Doğrulama Ekranını Aç →</a>' if novnc_url else ""
    msg = (
        f"🚨 <b>Google CAPTCHA Engeli!</b>\n"
        f"⚙️ <b>Motor:</b> {engine}{kw_line}\n"
        f"⏰ <b>Zaman:</b> {time.strftime('%H:%M:%S')}\n"
        f"Panelden doğrulama tarayıcısını açıp CAPTCHA'yı çözdükten sonra taramayı devam ettirebilirsiniz.{link_line}"
    )
    payload = urllib.parse.urlencode(
        {"chat_id": chat_id, "text": msg, "parse_mode": "HTML", "disable_web_page_preview": "true"}
    ).encode("utf-8")
    try:
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/sendMessage", data=payload, method="POST"
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            return bool(json.loads(resp.read().decode()).get("ok", False))
    except Exception:
        return False


def send_resolved_alert() -> bool:
    token, chat_id, _ = _telegram_config()
    if not token or not chat_id:
        return False
    msg = f"✅ <b>Google CAPTCHA Çözüldü!</b>\nTarama devam ediyor.\n⏰ {time.strftime('%H:%M:%S')}"
    payload = urllib.parse.urlencode(
        {"chat_id": chat_id, "text": msg, "parse_mode": "HTML"}
    ).encode("utf-8")
    try:
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/sendMessage", data=payload, method="POST"
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            return bool(json.loads(resp.read().decode()).get("ok", False))
    except Exception:
        return False
