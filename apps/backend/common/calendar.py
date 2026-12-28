"""Производственный календарь из файла data/calendar/ru.json (формат xmlcalendar.ru)."""

import json
from datetime import date
from pathlib import Path

from django.conf import settings

EMPTY = {"year": None, "days_off": [], "working_days": []}
_cache = {}


def parse_calendar(data):
    try:
        year = int(data["year"])
        months = data["months"]
    except (KeyError, TypeError, ValueError):
        return dict(EMPTY, days_off=[], working_days=[])
    days_off, working_days = [], []
    for item in months if isinstance(months, list) else []:
        try:
            month = int(item["month"])
            tokens = str(item.get("days", "")).split(",")
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        for token in tokens:
            token = token.strip()
            marker = token[-1:] if token[-1:] in {"+", "*"} else ""
            try:
                value = date(year, month, int(token.rstrip("+*")))
            except ValueError:
                continue
            if marker == "+":
                working_days.append(value.isoformat())
            elif not marker:
                days_off.append(value.isoformat())
    return {"year": year, "days_off": sorted(days_off), "working_days": sorted(working_days)}


def load_calendar(path=None):
    path = Path(path or settings.CALENDAR_FILE)
    try:
        stamp = path.stat().st_mtime_ns
    except OSError:
        return dict(EMPTY, days_off=[], working_days=[])
    cached = _cache.get(path)
    if cached and cached[0] == stamp:
        return cached[1]
    try:
        result = parse_calendar(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return dict(EMPTY, days_off=[], working_days=[])
    _cache[path] = (stamp, result)
    return result
