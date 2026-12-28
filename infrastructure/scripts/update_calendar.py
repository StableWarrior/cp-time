"""Скачивает производственный календарь РФ в единый файл data/calendar/ru.json.

Только стандартная библиотека. Запускать из любой папки:
    python3 infrastructure/scripts/update_calendar.py [--year 2027] [--file путь]

"""

import argparse
import os
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
URL = "https://xmlcalendar.ru/data/ru/{year}/calendar.json"


class NotPublished(Exception):
    """Сервис ответил 404: календарь на этот год ещё не опубликован."""


def default_year(today):
    return today.year + 1 if today.month == 12 else today.year


def fetch(url, attempts=3):
    request = urllib.request.Request(url, headers={"User-Agent": "cp-time-calendar-updater"})
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
                return response.read()
        except urllib.error.HTTPError as error:
            if error.code == 404:
                raise NotPublished(url) from None
            last = error
        except (urllib.error.URLError, TimeoutError) as error:
            last = error
        if attempt < attempts:
            time.sleep(2 * attempt)
    raise RuntimeError(f"Не удалось скачать {url}: {last}")


def save(path, raw):
    """Записывает файл атомарно: либо старое содержимое, либо новое целиком."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(raw)
        os.replace(temp, path)
    except BaseException:
        os.unlink(temp)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--year", type=int, default=default_year(date.today()))
    parser.add_argument("--file", type=Path, default=ROOT / "data" / "calendar" / "ru.json")
    parser.add_argument("--url", default=URL, help="шаблон адреса с {year}")
    args = parser.parse_args()

    try:
        raw = fetch(args.url.format(year=args.year))
    except NotPublished:
        print(f"{args.year}: календарь ещё не опубликован, файл не тронут")
        return 0
    except Exception as error:  # noqa: BLE001
        print(f"{args.year}: ОШИБКА: {error}", file=sys.stderr)
        return 1
    save(args.file, raw)
    print(f"{args.year}: {args.file} обновлён")
    return 0


if __name__ == "__main__":
    sys.exit(main())
