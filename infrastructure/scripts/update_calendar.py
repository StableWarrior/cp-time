"""Скачивает производственный календарь РФ с isdayoff.ru в единый файл data/calendar/ru.json.

В файле лежит календарь одного года: {"year": 2027, "days": "0110000..."}, по одному символу
на каждый день года (1 — нерабочий, 0 и 2 — рабочий, 2 — сокращённый предпраздничный).

Год по умолчанию: в декабре — следующий, в остальные месяцы — текущий.

Только стандартная библиотека. Запускать из любой папки:
    python3 infrastructure/scripts/update_calendar.py [--year 2027] [--file путь]
"""

import argparse
import calendar
import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
URL = "https://isdayoff.ru/api/getdata?year={year}&month={month:02d}&cc=ru&pre=1"
NO_DATA = "101"  # сервис отвечает этим кодом, когда данных за период ещё нет


class NotPublished(Exception):
    """Данных на этот год у сервиса ещё нет."""


def default_year(today):
    return today.year + 1 if today.month == 12 else today.year


def fetch(url, attempts=3):
    request = urllib.request.Request(url, headers={"User-Agent": "cp-time-calendar-updater"})
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
                return response.read().decode("utf-8").strip()
        except urllib.error.HTTPError as error:
            if error.code == 404:
                raise NotPublished(url) from None
            last = error
        except (urllib.error.URLError, TimeoutError) as error:
            last = error
        if attempt < attempts:
            time.sleep(2 * attempt)
    raise RuntimeError(f"Не удалось скачать {url}: {last}")


def month_days(url_template, year, month):
    """Строка по одному символу на день месяца. Ошибки сервиса приходят тем же текстом."""
    text = fetch(url_template.format(year=year, month=month))
    if text == NO_DATA:
        raise NotPublished(f"{year}-{month:02d}")
    expected = calendar.monthrange(year, month)[1]
    if len(text) != expected or not text.isdigit():
        raise RuntimeError(f"{year}-{month:02d}: неожиданный ответ сервиса: {text[:40]!r}")
    return text


def save(path, content):
    """Записывает файл атомарно: либо старое содержимое, либо новое целиком."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(content)
        # mkstemp создаёт файл с правами 0600, чтобы docker контейнер прочитал его
        os.chmod(temp, 0o644)
        os.replace(temp, path)
    except BaseException:
        os.unlink(temp)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--year", type=int, default=default_year(date.today()))
    parser.add_argument("--dir", type=Path, default=ROOT / "data" / "calendar")
    parser.add_argument("--url", default=URL, help="шаблон адреса с {year} и {month}")
    args = parser.parse_args()

    try:
        days = "".join(month_days(args.url, args.year, month) for month in range(1, 13))
    except NotPublished:
        print(f"{args.year}: данных ещё нет, файл года не тронут")
        return 0
    except Exception as error:  # noqa: BLE001
        print(f"{args.year}: ОШИБКА: {error}", file=sys.stderr)
        return 1
    target = args.dir / f"ru_{args.year}.json"
    save(target, json.dumps({"year": args.year, "days": days}, separators=(",", ":")))
    print(f"{args.year}: {target} обновлён")
    return 0


if __name__ == "__main__":
    sys.exit(main())
