"""Shared local calendar for V2 speech, profile validation and delivery.

Dates are civil dates in the profile time zone. The legacy {label, at}
representation continues to mean daily. Interval times are elapsed minutes.
"""
from datetime import date, datetime, time, timedelta


def validate(row):
    mode = row.get('repeat', 'daily')
    if mode not in ('daily', 'once', 'weekly', 'monthly', 'yearly', 'interval'):
        raise ValueError('Unknown repeat option')
    anchor = row.get('on', '')
    days = row.get('days', [])
    interval = row.get('every_minutes', 0)
    if anchor:
        if not isinstance(anchor, str) or date.fromisoformat(anchor).isoformat() != anchor:
            raise ValueError('Use YYYY-MM-DD')
        # Leave enough headroom for a leap-year lookup in next_occurrence.
        if date.fromisoformat(anchor).year > 9990:
            raise ValueError('Date outside supported calendar')
    elif mode in ('once', 'monthly', 'yearly', 'interval'):
        raise ValueError('Missing date')
    if (not isinstance(days, list) or any(type(d) is not int or not 0 <= d <= 6 for d in days)
            or len(set(days)) != len(days) or bool(days) != (mode == 'weekly')):
        raise ValueError('Invalid days of week')
    if type(interval) is not int or not (1 <= interval <= 525600 if mode == 'interval' else interval == 0):
        raise ValueError('Invalid interval')


def local_time(day, at, zone):
    """Pick the first instance of a repeated time. Skip nonexistent wall times."""
    value = datetime.combine(day, time.fromisoformat(at), tzinfo=zone)
    return value if datetime.fromtimestamp(value.timestamp(), zone) == value else None


def next_occurrence(row, start):
    """First scheduled minute at or after an aware datetime (including today)."""
    mode = row.get('repeat', 'daily')
    anchor = date.fromisoformat(row['on']) if row.get('on') else None
    zone = start.tzinfo
    if mode == 'interval':
        first = local_time(anchor, row['at'], zone)
        if first is None:
            return None
        step = 60 * row['every_minutes']
        delta = max(0, start.timestamp() - first.timestamp())
        from math import ceil
        return datetime.fromtimestamp(first.timestamp() + ceil(delta / step) * step, zone)
    day = max(start.date(), anchor or start.date())
    # A February 29 anniversary can skip a century year. A monthly reminder
    # on the 31st skips short months rather than changing the chosen day.
    for _ in range(9 if mode == 'yearly' else 16):
        if mode == 'once' and day != anchor:
            return None
        if mode in ('monthly', 'yearly'):
            month = anchor.month if mode == 'yearly' else day.month
            try:
                candidate = date(day.year, month, anchor.day)
            except ValueError:
                candidate = None
            if mode == 'yearly':
                day = date(day.year + 1, 1, 1)
            else:
                day = (day.replace(day=1) + timedelta(days=32)).replace(day=1)
        else:
            candidate = day
            day += timedelta(days=1)
            if mode == 'weekly' and candidate.weekday() not in row['days']:
                continue
        if candidate and (not anchor or candidate >= anchor):
            at = local_time(candidate, row['at'], zone)
            if at and at.timestamp() >= start.timestamp():
                return at
    return None
