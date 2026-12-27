"""Timezone-aware schedule arithmetic. Persist timestamps in UTC."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import re

UTC = timezone.utc
DEFAULTS = dict(schedule_mode='interval', run_time='03:00', timezone='Europe/Istanbul',
                weekdays=list(range(7)), window_enabled=False, window_start='02:00', window_end='06:00')


def normalize_settings(data):
    s = {**DEFAULTS, 'interval_hours':24, 'enabled':False, **data}
    if s['schedule_mode'] not in ('interval', 'fixed_time'):
        raise ValueError('Geçersiz zamanlama modu')
    try:
        ZoneInfo(s['timezone'])
    except (ZoneInfoNotFoundError, TypeError, ValueError):
        raise ValueError('Geçersiz saat dilimi') from None
    for key in ('run_time', 'window_start', 'window_end'):
        if not isinstance(s[key], str) or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', s[key]):
            raise ValueError(f'{key}: HH:MM biçimi gerekli')
    if type(s['enabled']) is not bool or type(s['window_enabled']) is not bool:
        raise ValueError('Etkinlik alanı boolean olmalı')
    if type(s['interval_hours']) not in (int, float) or not 0 < s['interval_hours'] <= 8760:
        raise ValueError('Aralık 0-8760 saat arasında olmalı')
    if not isinstance(s['weekdays'], list) or not s['weekdays'] or any(type(d) is not int or not 0 <= d <= 6 for d in s['weekdays']):
        raise ValueError('En az bir geçerli gün seçin')
    s['weekdays'] = sorted(set(s['weekdays']))
    if s['window_start'] == s['window_end']:
        raise ValueError('Pencere başlangıcı ve sonu farklı olmalı')
    if s['schedule_mode'] == 'fixed_time' and 'window_enabled' not in data:
        s['window_enabled'] = True
    if s['schedule_mode'] == 'fixed_time' and s['window_enabled'] and not _clock_in_window(s, s['run_time']):
        raise ValueError('Tarama saati izinli pencere içinde olmalı')
    return s


def parse_timestamp(value):
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            return dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)
    except (TypeError, ValueError):
        return None


def _clock_in_window(s, clock):
    start, end = s['window_start'], s['window_end']
    return start <= clock < end if start < end else clock >= start or clock < end


def in_window(s, now):
    return not s['window_enabled'] or _clock_in_window(s, now.astimezone(ZoneInfo(s['timezone'])).strftime('%H:%M'))


def next_window(s, now):
    if in_window(s, now):
        return now
    local = now.astimezone(ZoneInfo(s['timezone']))
    h, m = map(int, s['window_start'].split(':'))
    start = local.replace(hour=h, minute=m, second=0, microsecond=0)
    if start <= local:
        start += timedelta(days=1)
    return start.astimezone(UTC)


def slot_still_open(s, due, now):
    """A missed fixed slot can run only on its day / same overnight window."""
    zone = ZoneInfo(s['timezone'])
    local_due, local_now = due.astimezone(zone), now.astimezone(zone)
    if local_due.date() == local_now.date():
        return local_due.weekday() in s['weekdays'] and in_window(s,now)
    return bool(s['window_enabled'] and s['window_start'] > s['window_end'] and
        local_due.strftime('%H:%M') >= s['window_start'] and local_now.strftime('%H:%M') < s['window_end'] and
        local_now.date() == local_due.date() + timedelta(days=1) and local_due.weekday() in s['weekdays'])


def next_due(sched, now):
    now = now.astimezone(UTC)
    if sched['schedule_mode'] == 'interval':
        last = parse_timestamp(sched.get('started_at') or sched.get('last_run'))
        due = last + timedelta(hours=sched['interval_hours']) if last else now
        return next_window(sched, max(due, now))
    zone = ZoneInfo(sched['timezone'])
    local = now.astimezone(zone)
    hour, minute = map(int, sched['run_time'].split(':'))
    for offset in range(15):
        day = local.date() + timedelta(days=offset)
        candidate = datetime(day.year, day.month, day.day, hour, minute, tzinfo=zone).astimezone(UTC)
        valid_wall_time = candidate.astimezone(zone).replace(tzinfo=None) == datetime(day.year, day.month, day.day, hour, minute)
        if valid_wall_time and day.weekday() in sched['weekdays'] and candidate > now:
            return candidate
    raise ValueError('Çalışma günü bulunamadı')