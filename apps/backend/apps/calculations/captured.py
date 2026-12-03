"""Calculate captured source records with the same pure engine as daily previews."""

from datetime import date

from .engine import Entry, calculate


def captured_units(entries, rules):
    lines = calculate(
        [
            Entry(
                row["id"],
                row["employee_id"],
                date.fromisoformat(row["work_date"]),
                row["duration_minutes"],
                row["labels"]["rate_type_code"],
            )
            for row in entries
        ],
        rules,
    )
    return {line.entry_id: line.weighted_units for line in lines}
