"""Period summary; filtering never changes an employee's percentage denominator."""

from datetime import date
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.accounts.roles import Role, roles_for
from apps.calculations.captured import captured_units
from apps.calculations.engine import MICRO, minute_string, percent_allocation, percent_string
from apps.calculations.models import content_hash
from apps.calculations.selectors import (
    default_rule,
    lock_read_periods,
    rule_metadata,
    weighted_units,
)
from apps.departments.selectors import managed_department_ids
from apps.employees.models import Employee, EmployeeAssignmentHistory
from apps.time_entries.services import shared_security
from apps.timesheets.selectors import visible_snapshots
from common.errors import Conflict

from .dataset import DIMENSIONS, LABELS, calendar_days, measure
from .selectors import MAX_ENTRIES, MAX_SHEETS, monthly_report


def months_between(start, end):
    current = start.replace(day=1)
    while current <= end:
        yield current
        if current.year == end.year and current.month == end.month:
            break
        current = date(current.year + (current.month == 12), current.month % 12 + 1, 1)


def amounts(actual, weighted):
    return {
        "actual_minutes": actual,
        "actual_hours": measure(actual)["hours"],
        "weighted_units": weighted,
        "weighted_minutes": minute_string(weighted),
        "weighted_hours": format(Decimal(weighted) / (60 * MICRO), ".6f"),
    }


def total(items):
    return amounts(
        sum(item["actual_minutes"] for item in items),
        sum(item["weighted_units"] for item in items),
    )


def matches(entry, filters):
    return all((entry.get(key) or 0) == value for key, value in filters.items())


def granular_key(entry):
    return (
        entry["assignment_id"],
        *(entry[key] or 0 for key in DIMENSIONS),
        *(entry["labels"].get(key) or "" for key in LABELS),
        entry["labels"].get("department_name", ""),
        entry["labels"].get("position_name", ""),
    )


@transaction.atomic
def summary_report(
    *,
    actor,
    date_from,
    date_to,
    search="",
    employee_id=None,
    grouping="base",
    page=1,
    page_size=10,
    _full=False,
    _status=None,
    **filters,
):
    actor = shared_security(actor)
    roles = roles_for(actor)
    if not roles & {Role.ADMIN, Role.ACCOUNTANT, Role.MANAGER}:
        raise PermissionDenied()
    periods = {period.month: period for period in lock_read_periods(date_from, date_to)}
    months = list(months_between(date_from, date_to))
    lines, evidence, employee_info, rules = [], [], {}, {}
    blocked = set()
    if Role.MANAGER in roles and not roles & {Role.ADMIN, Role.ACCOUNTANT}:
        # The whole range must be visible, even when one month has no prepared sheet.
        blocked = set(
            EmployeeAssignmentHistory.objects.filter(
                valid_from__lte=calendar_days(months[-1])[-1]["date"]
            )
            .filter(Q(valid_to__isnull=True) | Q(valid_to__gt=months[0]))
            .exclude(department_id__in=managed_department_ids(actor))
            .exclude(employee__user=actor)
            .values_list("employee_id", flat=True)
        )
    if employee_id in blocked:
        raise NotFound()
    if employee_id is not None and not Employee.objects.filter(pk=employee_id).exists():
        raise NotFound()
    matching_ids = set()
    sheet_ids = set()
    sources = set()
    for month in months:
        report = monthly_report(
            actor=actor,
            month=month,
            employee_id=employee_id,
            status=_status,
            _full=True,
            _allow_empty_employee=True,
        )
        sources.add(report["source"])
        evidence.append(
            {
                "month": month.isoformat(),
                "period_id": report["period_id"],
                "status": report["period_status"],
                "closure_id": report["closure_id"],
                "input_hash": report["input_hash"],
            }
        )
        for group in report["groups"]:
            pk = group["employee_id"]
            if pk in blocked:
                continue
            sheet_ids.add(group["timesheet_id"])
            employee_info[pk] = {
                key: group[key] for key in ("employee_id", "employee_name", "personnel_number")
            }
            if all(
                word in f"{group['employee_name']} {group['personnel_number']}".casefold()
                for word in search.casefold().split()
            ):
                matching_ids.add(pk)
        entries = [entry for entry in report["entries"] if entry["employee_id"] not in blocked]
        if len(lines) + len(entries) > MAX_ENTRIES or len(sheet_ids) > MAX_SHEETS:
            raise ValidationError(
                "Слишком большой отчёт. Сократите период или выберите сотрудника."
            )
        units = {}
        if report["source"] == "snapshot":
            snapshots = visible_snapshots(actor).filter(
                closure_id=report["closure_id"],
                timesheet_id__in={group["timesheet_id"] for group in report["groups"]},
            )
            for snapshot in snapshots.iterator(chunk_size=10):
                rule = snapshot.payload["rule"]
                rules[rule["id"]] = {key: rule[key] for key in ("id", "version", "config_hash")} | {
                    "status": "APPROVED",
                    "provisional": False,
                }
                units.update(
                    {
                        line["entry_id"]: weighted_units(line["weighted_minutes"])
                        for line in snapshot.payload["calculation"]["lines"]
                    }
                )
        else:
            period = periods.get(month)
            rule = (
                period.calculation_rule if period and period.calculation_rule_id else default_rule()
            )
            rules[rule.pk] = rule_metadata(rule)
            units = captured_units(entries, rule.rules())
        for entry in entries:
            if entry["id"] not in units:
                raise Conflict(
                    "Расчёт записи в снимке недоступен.", code="report_calculation_missing"
                )
            if date_from.isoformat() <= entry["work_date"] <= date_to.isoformat():
                lines.append(
                    {
                        **entry,
                        "actual_minutes": entry["duration_minutes"],
                        "weighted_units": units[entry["id"]],
                    }
                )
    if employee_id is not None and employee_id not in employee_info:
        raise NotFound()
    lines = [line for line in lines if line["employee_id"] in matching_ids]
    employees = []
    selected_grains = []
    all_grains = []
    for pk in sorted(matching_ids, key=lambda key: (employee_info[key]["personnel_number"], key)):
        employee_lines = [line for line in lines if line["employee_id"] == pk]
        grains = {}
        for entry in employee_lines:
            key = granular_key(entry)
            if key not in grains:
                grains[key] = {**entry, "actual_minutes": 0, "weighted_units": 0, "entry_ids": []}
            item = grains[key]
            item["actual_minutes"] += entry["actual_minutes"]
            item["weighted_units"] += entry["weighted_units"]
            item["entry_ids"].append(entry["id"])
        percentages = percent_allocation(
            (key, grain["weighted_units"]) for key, grain in grains.items()
        )
        rows = {}
        for key, grain in grains.items():
            grain["percent_units"] = percentages[key]
            all_grains.append(grain)
            if not matches(grain, filters):
                continue
            selected_grains.append(grain)
            dimensions = ["service_id", "concessionaire_id"]
            names = ["service_name", "concessionaire_name"]
            if grouping == "extended":
                dimensions.append("work_type_id")
                names.append("work_type_name")
            row_key = (
                grain["assignment_id"],
                *(grain[name] or 0 for name in dimensions),
                *(grain["labels"].get(name) or "Не указано" for name in names),
            )
            if row_key not in rows:
                rows[row_key] = {
                    "id": f"{pk}:{len(rows)}",
                    "assignment_id": grain["assignment_id"],
                    "department_id": grain["department_id"],
                    **{name: grain.get(name) for name in ("service_id", "concessionaire_id")},
                    "work_type_id": grain["work_type_id"] if grouping == "extended" else None,
                    **{
                        name: grain["labels"].get(name) or "Не указано"
                        for name in (
                            "department_name",
                            "position_name",
                            "service_name",
                            "concessionaire_name",
                        )
                    },
                    "work_type_name": grain["labels"].get("work_type_name", "")
                    if grouping == "extended"
                    else "",
                    "actual_minutes": 0,
                    "weighted_units": 0,
                    "percent_units": 0,
                    "entry_ids": [],
                }
            row = rows[row_key]
            for key in ("actual_minutes", "weighted_units", "percent_units"):
                row[key] += grain[key]
            row["entry_ids"].extend(grain["entry_ids"])
        if filters and not rows:
            continue
        result_rows = [
            {
                **row,
                **amounts(row["actual_minutes"], row["weighted_units"]),
                "percent": percent_string(row["percent_units"]),
            }
            for row in rows.values()
        ]
        employees.append(
            {
                **employee_info[pk],
                "rows": result_rows,
                "denominator": total(employee_lines),
                "selected": total(result_rows),
                "selected_percent": percent_string(
                    sum(row["percent_units"] for row in result_rows)
                ),
            }
        )
    count = len(employees)
    if page > max(1, (count + page_size - 1) // page_size):
        raise NotFound("Страница свода не найдена.")
    preview = any(item["status"] != "CLOSED" for item in evidence)
    totals = total(selected_grains)
    denominator = total(all_grains)
    # Company percentages allocate total labour, never average individual percentages.
    company_percent = percent_allocation(
        (index, item["weighted_units"]) for index, item in enumerate(all_grains)
    )
    selected_ids = {entry_id for grain in selected_grains for entry_id in grain["entry_ids"]}
    breakdowns = {}
    for dimension in ("department", "service", "concessionaire", "work_type"):
        items = {}
        for index, grain in enumerate(all_grains):
            if not any(entry_id in selected_ids for entry_id in grain["entry_ids"]):
                continue
            pk = grain[f"{dimension}_id"]
            item = items.setdefault(
                pk,
                {
                    "id": pk,
                    "name": grain["labels"].get(f"{dimension}_name") or "Не указано",
                    "actual_minutes": 0,
                    "weighted_units": 0,
                    "percent_units": 0,
                },
            )
            item["actual_minutes"] += grain["actual_minutes"]
            item["weighted_units"] += grain["weighted_units"]
            item["percent_units"] += company_percent[index]
        breakdowns[dimension] = [
            {
                **item,
                **amounts(item["actual_minutes"], item["weighted_units"]),
                "percent": percent_string(item["percent_units"]),
            }
            for item in items.values()
        ]
    return {
        "format_version": "SUMMARY_V1",
        "date_from": date_from,
        "date_to": date_to,
        "grouping": grouping,
        "source": next(iter(sources)) if len(sources) == 1 else "mixed",
        "preview": preview,
        "provisional": any(rule["provisional"] for rule in rules.values()),
        "rules": list(rules.values()),
        "periods": evidence,
        "generated_at": timezone.now(),
        "input_hash": content_hash(
            {
                "periods": evidence,
                "from": date_from.isoformat(),
                "to": date_to.isoformat(),
                "filters": filters,
                "grouping": grouping,
                "employees": employees,
                "rules": list(rules.values()),
            }
        ),
        "count": count,
        "page": page,
        "page_size": page_size,
        "totals": totals,
        "denominator": denominator,
        "breakdowns": breakdowns,
        "employees": employees if _full else employees[(page - 1) * page_size : page * page_size],
    }
