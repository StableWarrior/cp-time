"""Review examples evaluated by the same engine as real entries; no database writes."""

from datetime import date, timedelta
from decimal import Decimal

from .engine import MICRO, Entry, calculate, minute_string


def rule_examples(rule):
    day = date(2026, 1, 1)
    cases = [
        ("8 часов обычной работы", [(480, "REGULAR", 0)]),
        ("2 часа сверхурочных за день", [(120, "OVERTIME", 0)]),
        ("4 часа сверхурочных за день", [(240, "OVERTIME", 0)]),
        (
            "Два проекта по 2 сверхурочных часа в один день",
            [(120, "OVERTIME", 0), (120, "OVERTIME", 0)],
        ),
        ("По 2 сверхурочных часа в разные дни", [(120, "OVERTIME", 0), (120, "OVERTIME", 1)]),
        ("8 часов по тарифу «Выходные и праздники»", [(480, "WEEKEND_HOLIDAY", 0)]),
    ]
    result = []
    for label, values in cases:
        lines = calculate(
            [
                Entry(index, 1, day + timedelta(days=offset), minutes, code)
                for index, (minutes, code, offset) in enumerate(values, 1)
            ],
            rule.rules(),
        )
        units = sum(line.weighted_units for line in lines)
        result.append(
            {
                "label": label,
                "actual_minutes": sum(line.actual_minutes for line in lines),
                "weighted_minutes": minute_string(units),
                "weighted_hours": format(Decimal(units) / (60 * MICRO), ".6f"),
                "parts_hours": [
                    format(Decimal(line.weighted_units) / (60 * MICRO), ".6f") for line in lines
                ],
            }
        )
    return result
