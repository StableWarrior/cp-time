"""
Распарсивает производственный календарь из файла ru.json
"""

import json
import logging
from datetime import date, timedelta
from pathlib import Path

from django.conf import settings

logger = logging.getLogger(__name__)
_cache = {}


def parse_year(data):
    """Один год: (год, нерабочие, рабочие на месте выходных) или None, если файл неверный."""
    try:
        year = int(data["year"])
        days = str(data["days"])
        start = date(year, 1, 1)
        length = (date(year + 1, 1, 1) - start).days
    except (KeyError, TypeError, ValueError):
        return None
    if len(days) != length:
        return None
    days_off, working_days = [], []
    for offset, code in enumerate(days):
        value = start + timedelta(days=offset)
        if code == "1":
            days_off.append(value.isoformat())
        elif code in {"0", "2", "4"} and value.weekday() >= 5:
            working_days.append(value.isoformat())  # рабочий день на месте выходного
    return year, days_off, working_days


def load_year(path):
    """Файл одного года. Повреждённый или нечитаемый файл пропускается (None)."""
    try:
        stamp = path.stat().st_mtime_ns
    except OSError:
        return None
    cached = _cache.get(path)
    if cached and cached[0] == stamp:
        return cached[1]
    try:
        result = parse_year(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError) as error:
        logger.warning("Файл календаря %s не прочитан: %s", path, error)
        return None
    _cache[path] = (stamp, result)
    return result


def load_calendar(directory=None):
    """Все годы из папки. Нет папки или файлов: пустой результат (будут только выходные)."""
    directory = Path(directory or settings.CALENDAR_DIR)
    years = {}
    for path in sorted(directory.glob("ru_*.json")):
        loaded = load_year(path)
        if loaded:
            years[loaded[0]] = loaded
    return {
        "years": sorted(years),
        "days_off": [day for year in sorted(years) for day in years[year][1]],
        "working_days": [day for year in sorted(years) for day in years[year][2]],
    }
