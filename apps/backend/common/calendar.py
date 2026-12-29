"""
Распарсивает производственный календарь из файла ru.json
"""

import json
from datetime import date, timedelta
from pathlib import Path

from django.conf import settings

_cache = {}


def empty():
    return {"year": None, "days_off": [], "working_days": []}


def parse_calendar(data):
    try:
        year = int(data["year"])
        days = str(data["days"])
        start = date(year, 1, 1)
        length = (date(year + 1, 1, 1) - start).days
    except (KeyError, TypeError, ValueError):
        return empty()
    if len(days) != length:
        return empty()
    days_off, working_days = [], []
    for offset, code in enumerate(days):
        value = start + timedelta(days=offset)
        if code == "1":
            days_off.append(value.isoformat())
        elif code in {"0", "2", "4"} and value.weekday() >= 5:
            working_days.append(value.isoformat())  # рабочий день на месте выходного
    return {"year": year, "days_off": days_off, "working_days": working_days}


def load_calendar(path=None):
    """Календарь из файла. Нет файла или он повреждён: пустой результат (будут только выходные)."""
    path = Path(path or settings.CALENDAR_FILE)
    try:
        stamp = path.stat().st_mtime_ns
    except OSError:
        return empty()
    cached = _cache.get(path)
    if cached and cached[0] == stamp:
        return cached[1]
    try:
        result = parse_calendar(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return empty()
    _cache[path] = (stamp, result)
    return result
