from datetime import date, timedelta
from decimal import Decimal, localcontext
from itertools import permutations

import pytest

from apps.calculations.engine import (
    Entry,
    Rules,
    allocate_units,
    calculate,
    factor_units,
    minute_string,
    percent_allocation,
)

DAY = date(2024, 2, 29)


@pytest.mark.parametrize(
    "minutes,code,expected",
    [
        (480, "REGULAR", "480.000000"),
        (120, "OVERTIME", "180.000000"),
        (240, "OVERTIME", "420.000000"),
        (480, "WEEKEND_HOLIDAY", "960.000000"),
        (30, "OVERTIME", "45.000000"),
    ],
)
def test_business_examples(minutes, code, expected):
    result = calculate([Entry(1, 1, DAY, minutes, code)])
    assert result[0].actual_minutes == minutes
    assert minute_string(result[0].weighted_units) == expected


def test_day_employee_boundaries_and_mutually_exclusive_rates():
    same = [Entry(1, 1, DAY, 120, "OVERTIME"), Entry(2, 1, DAY, 120, "OVERTIME")]
    assert [line.weighted_units for line in calculate(same)] == [210_000_000] * 2
    for separate in [
        Entry(2, 1, DAY + timedelta(days=1), 120, "OVERTIME"),
        Entry(2, 2, DAY, 120, "OVERTIME"),
    ]:
        assert sum(line.weighted_units for line in calculate([same[0], separate])) == 360_000_000
    mixed = [
        Entry(1, 1, DAY, 480, "REGULAR"),
        Entry(2, 1, DAY, 240, "OVERTIME"),
        Entry(3, 1, DAY, 30, "WEEKEND_HOLIDAY"),
    ]
    assert sum(line.weighted_units for line in calculate(mixed)) == 960_000_000
    assert calculate([]) == ()


def test_fractional_allocation_is_exact_stable_and_independent_of_decimal_context():
    entries = [Entry(pk, 1, DAY, minutes, "OVERTIME") for pk, minutes in enumerate([1, 2, 130], 1)]
    expected = calculate(entries)
    assert sum(line.weighted_units for line in expected) == 206_000_000
    assert [line.weighted_units for line in expected] == [1_548_872, 3_097_744, 201_353_384]
    with localcontext() as context:
        context.prec = 2
        for ordering in permutations(entries):
            assert calculate(ordering) == expected
        assert factor_units(Decimal("1.234567")) == 1_234_567
        assert minute_string(201_353_384) == "201.353384"
    tied = calculate([Entry(pk, 1, DAY, 20, "OVERTIME") for pk in range(7, 0, -1)])
    assert [line.weighted_units for line in tied] == [31_428_572] * 3 + [31_428_571] * 4
    assert (
        sum(line.weighted_units for line in tied)
        == calculate([Entry(1, 1, DAY, 140, "OVERTIME")])[0].weighted_units
    )


def test_percentage_remainders_and_zero():
    assert percent_allocation([(3, 1), (2, 1), (1, 1)]) == {3: 3333, 2: 3333, 1: 3334}
    assert percent_allocation([]) == {}
    assert percent_allocation([(1, 0)]) == {1: 0}
    assert allocate_units(15_000_000, [(1, 1), (2, 2), (3, 7)]) == {
        1: 1_500_000,
        2: 3_000_000,
        3: 10_500_000,
    }


@pytest.mark.parametrize(
    "value", [1.5, True, "NaN", "Infinity", "-1", "0", "100.000001", "1.0000001"]
)
def test_inexact_or_invalid_factor_is_rejected(value):
    with pytest.raises(ValueError):
        factor_units(value)


@pytest.mark.parametrize("minutes", [0, -1, 1441, 30.0, True, "30"])
def test_engine_accepts_only_actual_integer_minutes(minutes):
    with pytest.raises(ValueError):
        calculate([Entry(1, 1, DAY, minutes, "OVERTIME")])


def test_duplicate_unknown_rate_and_daily_overflow_fail_closed():
    entry = Entry(1, 1, DAY, 800, "REGULAR")
    for rows in [
        [entry, entry],
        [entry, Entry(2, 1, DAY, 800, "OVERTIME")],
        [Entry(1, 1, DAY, 1, "COMBINED")],
    ]:
        with pytest.raises(ValueError):
            calculate(rows)
    with pytest.raises(ValueError):
        Rules(overtime_threshold_minutes=True)
