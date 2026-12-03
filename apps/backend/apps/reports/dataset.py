"""Monthly actual-time dataset. Integer minutes are never rounded or weighted here."""

from calendar import monthrange
from datetime import timedelta

DIMENSIONS = ("rate_type_id", "service_id", "concessionaire_id", "work_type_id")
LABELS = ("rate_type_name", "service_name", "concessionaire_name", "work_type_name")


def measure(minutes):
    return {"minutes": minutes, "hours": f"{minutes // 60}:{minutes % 60:02d}"}


def calendar_days(month):
    return [
        {
            "date": (day := month + timedelta(days=index)).isoformat(),
            "day": day.day,
            "weekday": day.isoweekday(),
            "is_weekend": day.weekday() >= 5,
        }
        for index in range(monthrange(month.year, month.month)[1])
    ]


def empty_cells(days):
    return [None for _ in days]


def add_cell(cells, day_index, entry):
    cell = cells[day_index]
    if cell is None:
        cell = {**measure(0), "entry_ids": []}
        cells[day_index] = cell
    cell.update(measure(cell["minutes"] + entry["duration_minutes"]))
    cell["entry_ids"].append(entry["id"])


def build_groups(sheets, days, filters):
    groups = {}
    entries = []
    for sheet in sheets:
        meta = sheet["meta"]
        rows = sheet["entries"]
        for entry in rows:
            if any(
                key in filters and (entry.get(key) or 0) != filters[key]
                for key in (*DIMENSIONS, "department_id")
            ):
                continue
            labels = entry["labels"]
            group_key = (meta["employee_id"], entry["assignment_id"])
            if group_key not in groups:
                groups[group_key] = {
                    **meta,
                    "id": f"{meta['employee_id']}:{entry['assignment_id']}",
                    "assignment_id": entry["assignment_id"],
                    "department_id": entry["department_id"],
                    "department_name": labels.get("department_name") or "Без подразделения",
                    "position_name": labels.get("position_name") or "Без должности",
                    "cells": empty_cells(days),
                    "total": measure(0),
                    "rows": {},
                }
            group = groups[group_key]
            # A renamed catalog must not silently relabel older captured source records.
            key = tuple(entry[name] for name in DIMENSIONS) + tuple(
                labels.get(name) for name in LABELS
            )
            if key not in group["rows"]:
                group["rows"][key] = {
                    "id": f"{group['id']}:{len(group['rows'])}",
                    **{name: entry[name] for name in DIMENSIONS},
                    **{name: labels.get(name) or "Не указано" for name in LABELS},
                    "rate_code": labels.get("rate_type_code", ""),
                    "cells": empty_cells(days),
                    "total": measure(0),
                }
            row = group["rows"][key]
            index = int(entry["work_date"][-2:]) - 1
            for target in [row, group]:
                add_cell(target["cells"], index, entry)
                target["total"] = measure(target["total"]["minutes"] + entry["duration_minutes"])
            entries.append(entry)
        # Keep genuinely empty prepared sheets visible; dimension filters require actual rows.
        if not rows and not any(key in filters for key in DIMENSIONS):
            for assignment in sheet["assignments"]:
                if (
                    "department_id" in filters
                    and assignment["department_id"] != filters["department_id"]
                ):
                    continue
                key = (meta["employee_id"], assignment["id"])
                groups[key] = {
                    **meta,
                    "id": f"{meta['employee_id']}:{assignment['id']}",
                    "assignment_id": assignment["id"],
                    **{
                        key: assignment[key]
                        for key in ("department_id", "department_name", "position_name")
                    },
                    "cells": empty_cells(days),
                    "total": measure(0),
                    "rows": {},
                }
    result = []
    for group in groups.values():
        group["rows"] = sorted(
            group["rows"].values(), key=lambda row: tuple(row[name] for name in LABELS)
        )
        result.append(group)
    result.sort(
        key=lambda group: (group["department_name"], group["personnel_number"], group["id"])
    )
    return result, entries


def summarize(groups, days):
    total = 0
    departments = {}
    employees = {}
    daily = [0 for _ in days]
    for group in groups:
        minutes = group["total"]["minutes"]
        total += minutes
        employee = employees.setdefault(
            group["employee_id"],
            {
                "id": group["employee_id"],
                "name": group["employee_name"],
                "personnel_number": group["personnel_number"],
                "total": measure(0),
            },
        )
        employee["total"] = measure(employee["total"]["minutes"] + minutes)
        department = departments.setdefault(
            group["department_id"],
            {
                "id": group["department_id"],
                "name": group["department_name"],
                "total": measure(0),
            },
        )
        department["total"] = measure(department["total"]["minutes"] + minutes)
        for index, cell in enumerate(group["cells"]):
            daily[index] += cell["minutes"] if cell else 0
    return {
        "total": measure(total),
        "daily_totals": [measure(value) for value in daily],
        "department_totals": list(departments.values()),
        "employee_totals": list(employees.values()),
    }
