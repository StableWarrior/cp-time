"""Exact, deterministic calculation. No Django, database, mutable state or float."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from fractions import Fraction

MICRO = 1_000_000
ENGINE_VERSION = "DAILY_PROPORTIONAL_V1"
DEFAULT_RULE_VERSION = "DAILY_PROPORTIONAL_V1"
RATE_CODES = {"REGULAR", "OVERTIME", "WEEKEND_HOLIDAY"}


def factor_units(value):
    if not isinstance(value, (Decimal, str, int)) or isinstance(value, bool):
        raise ValueError("Коэффициент должен быть точным десятичным значением.")
    try:
        amount = Fraction(value) * MICRO
    except (ValueError, TypeError, ZeroDivisionError, OverflowError) as exc:
        raise ValueError("Недопустимый коэффициент.") from exc
    if amount.denominator != 1 or not 0 < amount.numerator <= 100 * MICRO:
        raise ValueError("Коэффициент должен быть от 0 до 100, до 6 знаков после запятой.")
    return amount.numerator


def minute_string(units):
    if type(units) is not int or units < 0:
        raise ValueError("Недопустимое число долей минуты.")
    return f"{units // MICRO}.{units % MICRO:06d}"


def percent_string(basis_points):
    return f"{basis_points // 100}.{basis_points % 100:02d}"


def allocate_units(total, weights):
    """Largest remainders, stable comparable keys only as a tie-breaker."""
    if type(total) is not int or total < 0:
        raise ValueError("Отрицательный или нецелый итог распределения.")
    items = list(weights)
    if len({key for key, _ in items}) != len(items):
        raise ValueError("Повторяющийся ключ распределения.")
    if any(type(weight) is not int or weight < 0 for _, weight in items):
        raise ValueError("Веса должны быть целыми неотрицательными числами.")
    denominator = sum(weight for _, weight in items)
    if denominator == 0:
        if total:
            raise ValueError("Нельзя распределить ненулевой итог по нулевым весам.")
        return {key: 0 for key, _ in items}
    values = {key: total * weight // denominator for key, weight in items}
    ordered = sorted(items, key=lambda item: (-(total * item[1] % denominator), item[0]))
    for key, _ in ordered[: total - sum(values.values())]:
        values[key] += 1
    return values


def percent_allocation(weights):
    items = list(weights)
    return allocate_units(10000 if any(weight for _, weight in items) else 0, items)


@dataclass(frozen=True)
class Rules:
    overtime_threshold_minutes: int = 120
    regular_units: int = MICRO
    overtime_first_units: int = 1_500_000
    overtime_after_units: int = 2 * MICRO
    weekend_units: int = 2 * MICRO

    def __post_init__(self):
        if (
            type(self.overtime_threshold_minutes) is not int
            or not 0 <= self.overtime_threshold_minutes <= 1440
        ):
            raise ValueError("Порог сверхурочных должен быть целым числом 0–1440.")
        for units in [
            self.regular_units,
            self.overtime_first_units,
            self.overtime_after_units,
            self.weekend_units,
        ]:
            if type(units) is not int or not 0 < units <= 100 * MICRO:
                raise ValueError("Недопустимый коэффициент правила.")


@dataclass(frozen=True)
class Entry:
    entry_id: int
    employee_id: int
    work_date: date
    minutes: int
    rate_code: str


@dataclass(frozen=True)
class Line:
    entry_id: int
    employee_id: int
    work_date: date
    actual_minutes: int
    weighted_units: int
    rate_code: str


def calculate(entries, rules=Rules()):
    groups = defaultdict(list)
    ids = set()
    for item in entries:
        if type(item.entry_id) is not int or item.entry_id < 1 or item.entry_id in ids:
            raise ValueError("ID записи должен быть положительным и уникальным.")
        ids.add(item.entry_id)
        if (
            type(item.employee_id) is not int
            or item.employee_id < 1
            or type(item.work_date) is not date
        ):
            raise ValueError("Некорректный сотрудник или дата.")
        if type(item.minutes) is not int or not 1 <= item.minutes <= 1440:
            raise ValueError("Фактическое время должно быть целым числом 1–1440 минут.")
        if item.rate_code not in RATE_CODES:
            raise ValueError("Неизвестный тип тарифа.")
        groups[(item.employee_id, item.work_date)].append(item)
    output = []
    for _, items in sorted(groups.items()):
        if sum(item.minutes for item in items) > 1440:
            raise ValueError("Сумма фактических минут дня превышает 1440.")
        overtime = [item for item in items if item.rate_code == "OVERTIME"]
        total = sum(item.minutes for item in overtime)
        first = min(total, rules.overtime_threshold_minutes)
        weighted = first * rules.overtime_first_units + (total - first) * rules.overtime_after_units
        allocated = allocate_units(weighted, [(item.entry_id, item.minutes) for item in overtime])
        for item in sorted(items, key=lambda item: item.entry_id):
            units = (
                allocated[item.entry_id]
                if item.rate_code == "OVERTIME"
                else item.minutes
                * (rules.regular_units if item.rate_code == "REGULAR" else rules.weekend_units)
            )
            output.append(
                Line(
                    item.entry_id,
                    item.employee_id,
                    item.work_date,
                    item.minutes,
                    units,
                    item.rate_code,
                )
            )
    return tuple(output)
