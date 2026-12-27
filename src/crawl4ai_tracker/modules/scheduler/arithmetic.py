"""Pure timezone-aware schedule arithmetic (UTC persisted)."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

UTC = UTC

DEFAULTS: dict[str, Any] = {
    "schedule_mode": "interval",
    "run_time": "03:00",
    "timezone": "Europe/Istanbul",
    "weekdays": list(range(7)),
    "window_enabled": False,
    "window_start": "02:00",
    "window_end": "06:00",
}


def normalize_settings(data: dict[str, Any]) -> dict[str, Any]:
    s = {**DEFAULTS, "interval_hours": 24, "enabled": False, **data}
    if s["schedule_mode"] not in ("interval", "fixed_time"):
        raise ValueError("Geçersiz zamanlama modu")
    try:
        ZoneInfo(s["timezone"])
    except (ZoneInfoNotFoundError, TypeError, ValueError):
        raise ValueError("Geçersiz saat dilimi") from None
    for key in ("run_time", "window_start", "window_end"):
        if not isinstance(s[key], str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", s[key]):
            raise ValueError(f"{key}: HH:MM biçimi gerekli")
    if not isinstance(s["enabled"], bool) or not isinstance(s["window_enabled"], bool):
        raise ValueError("Etkinlik alanı boolean olmalı")
    if not isinstance(s["interval_hours"], (int, float)) or not 0 < s["interval_hours"] <= 8760:
        raise ValueError("Aralık 1-8760 saat arasında olmalı")
    weekdays = s["weekdays"]
    if (
        not isinstance(weekdays, list)
        or not weekdays
        or any(not isinstance(d, int) or not 0 <= d <= 6 for d in weekdays)
    ):
        raise ValueError("En az bir geçerli gün seçin")
    s["weekdays"] = sorted(set(weekdays))
    if s["window_start"] == s["window_end"]:
        raise ValueError("Pencere başlangıcı ve sonu farklı olmalı")
    if s["schedule_mode"] == "fixed_time" and "window_enabled" not in data:
        s["window_enabled"] = True
    if s["schedule_mode"] == "fixed_time" and s["window_enabled"] and not _clock_in_window(s, s["run_time"]):
        raise ValueError("Tarama saati izinli pencere içinde olmalı")
    return s


def parse_timestamp(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
        return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    except (TypeError, ValueError):
        return None


def _clock_in_window(s: dict[str, Any], clock: str) -> bool:
    start, end = s["window_start"], s["window_end"]
    return start <= clock < end if start < end else (clock >= start or clock < end)


def in_window(s: dict[str, Any], now: datetime) -> bool:
    if not s["window_enabled"]:
        return True
    local_clock = now.astimezone(ZoneInfo(s["timezone"])).strftime("%H:%M")
    return _clock_in_window(s, local_clock)


def next_window(s: dict[str, Any], now: datetime) -> datetime:
    if in_window(s, now):
        return now
    local = now.astimezone(ZoneInfo(s["timezone"]))
    h, m = map(int, s["window_start"].split(":"))
    start = local.replace(hour=h, minute=m, second=0, microsecond=0)
    if start <= local:
        start += timedelta(days=1)
    return start.astimezone(UTC)


def next_due(sched: dict[str, Any], now: datetime) -> datetime:
    now = now.astimezone(UTC)
    if sched["schedule_mode"] == "interval":
        last = parse_timestamp(sched.get("started_at") or sched.get("last_run"))
        due = last + timedelta(hours=sched["interval_hours"]) if last else now
        return next_window(sched, max(due, now))
    zone = ZoneInfo(sched["timezone"])
    local = now.astimezone(zone)
    hour, minute = map(int, sched["run_time"].split(":"))
    for offset in range(15):
        day = local.date() + timedelta(days=offset)
        candidate = datetime(day.year, day.month, day.day, hour, minute, tzinfo=zone).astimezone(UTC)
        valid_wall = candidate.astimezone(zone).replace(tzinfo=None) == datetime(
            day.year, day.month, day.day, hour, minute
        )
        if valid_wall and day.weekday() in sched["weekdays"] and candidate > now:
            return candidate
    raise ValueError("Çalışma günü bulunamadı")
