from collections import defaultdict

from django.db import connection, transaction
from django.db.models import Q
from rest_framework.exceptions import NotFound, ValidationError

from apps.accounts.roles import Role, roles_for
from apps.departments.selectors import managed_department_ids
from apps.time_entries.models import EmployeeDay, TimeEntry
from apps.time_entries.selectors import target_employee
from apps.timesheets.models import ReportingPeriod
from common.errors import Conflict

from .engine import (
    DEFAULT_RULE_VERSION,
    Entry,
    calculate,
    minute_string,
    percent_allocation,
    percent_string,
)
from .models import CalculationRuleVersion, content_hash

DIMENSIONS = ("service_id", "concessionaire_id", "work_type_id")


def default_rule():
    rule = CalculationRuleVersion.objects.filter(version=DEFAULT_RULE_VERSION).first()
    if rule is None:
        raise Conflict("Базовая версия расчётов не установлена.", code="calculation_rule_missing")
    return rule


def rule_metadata(rule):
    return {
        "id": rule.pk,
        "version": rule.version,
        "status": rule.status,
        "config_hash": rule.config_hash,
        "provisional": rule.status != rule.Status.APPROVED,
    }


def calculate_day(employee, work_date, rule=None):
    if rule is None:
        period = (
            ReportingPeriod.objects.filter(month=work_date.replace(day=1))
            .select_related("calculation_rule")
            .first()
        )
        rule = period.calculation_rule if period and period.calculation_rule_id else default_rule()
    day = EmployeeDay.objects.filter(employee=employee, work_date=work_date).first()
    entries = list(
        TimeEntry.objects.filter(day=day, is_deleted=False)
        .select_related("rate_type")
        .order_by("pk")
    )
    source = [
        {
            "entry_id": row.pk,
            "revision": row.revision,
            "actual_minutes": row.duration_minutes,
            "rate_code": row.rate_type.code,
            "assignment_id": row.assignment_id,
            **{key: getattr(row, key) for key in DIMENSIONS},
            "labels": row.labels,
        }
        for row in entries
    ]
    lines = calculate(
        [
            Entry(row.pk, employee.pk, work_date, row.duration_minutes, row.rate_type.code)
            for row in entries
        ],
        rule.rules(),
    )
    units = {line.entry_id: line.weighted_units for line in lines}
    inputs = {
        "employee_id": employee.pk,
        "work_date": work_date.isoformat(),
        "revision": day.revision if day else 0,
        "rule": rule_metadata(rule),
        "entries": source,
    }
    result = {
        "employee_id": employee.pk,
        "work_date": work_date.isoformat(),
        "revision": inputs["revision"],
        "rule": inputs["rule"],
        "total_minutes": sum(row.duration_minutes for row in entries),
        "weighted_minutes": minute_string(sum(units.values())),
        "lines": [
            {**row, "weighted_minutes": minute_string(units[row["entry_id"]])} for row in source
        ],
    }
    return {**result, "input_hash": content_hash(inputs), "result_hash": content_hash(result)}


def lock_read_periods(date_from, date_to):
    # Same ordering as time mutations. Shared row locks allow simultaneous readers.
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT id FROM timesheets_reportingperiod WHERE month >= %s AND month <= %s "
            "ORDER BY month FOR SHARE",
            [date_from.replace(day=1), date_to.replace(day=1)],
        )
        ids = [row[0] for row in cursor.fetchall()]
    return list(
        ReportingPeriod.objects.filter(pk__in=ids)
        .select_related("calculation_rule")
        .order_by("month")
    )


def authorize_range(actor, employee, date_from, date_to):
    if employee.user_id == actor.pk or roles_for(actor) & {Role.ADMIN, Role.ACCOUNTANT}:
        return
    assignments = employee.assignments.filter(valid_from__lte=date_to).filter(
        Q(valid_to__isnull=True) | Q(valid_to__gt=date_from)
    )
    if (
        not assignments.exists()
        or assignments.exclude(department_id__in=managed_department_ids(actor)).exists()
    ):
        # Never show a partial denominator or reveal the other department's totals.
        raise NotFound()


def weighted_units(value):
    whole, fraction = value.split(".")
    return int(whole) * 1_000_000 + int(fraction)


def totals(lines):
    return {
        "actual_minutes": sum(line["actual_minutes"] for line in lines),
        "weighted_minutes": minute_string(
            sum(weighted_units(line["weighted_minutes"]) for line in lines)
        ),
    }


@transaction.atomic
def preview(*, actor, date_from, date_to, employee_id=None, rule_version_id=None, **filters):
    from apps.time_entries.services import shared_security

    actor = shared_security(actor)
    employee = target_employee(actor, employee_id)
    authorize_range(actor, employee, date_from, date_to)
    periods = lock_read_periods(date_from, date_to)
    override = None
    if rule_version_id is not None:
        override = CalculationRuleVersion.objects.filter(pk=rule_version_id).first()
        if override is None:
            raise NotFound("Версия расчётов не найдена.")
    query = EmployeeDay.objects.filter(
        employee=employee, work_date__range=(date_from, date_to)
    ).order_by("work_date")
    if TimeEntry.objects.filter(day__in=query, is_deleted=False).count() > 10000:
        raise ValidationError("Слишком много записей; сократите диапазон дат.")
    rules = {
        period.month: override or period.calculation_rule or default_rule() for period in periods
    }
    if not rules:
        rules[date_from.replace(day=1)] = override or default_rule()
    for rule in {rule.pk: rule for rule in rules.values()}.values():
        rule.rules()
    days = [
        calculate_day(employee, day.work_date, rules[day.work_date.replace(day=1)]) for day in query
    ]
    lines = [
        {**line, "work_date": day["work_date"], "rule_version_id": day["rule"]["id"]}
        for day in days
        for line in day["lines"]
    ]
    grouped = defaultdict(list)
    for line in lines:
        grouped[tuple(line[key] or 0 for key in DIMENSIONS)].append(line)
    weights = [
        (key, sum(weighted_units(line["weighted_minutes"]) for line in items))
        for key, items in grouped.items()
    ]
    percentages = percent_allocation(weights)
    groups = [
        {
            **dict(zip(DIMENSIONS, (value or None for value in key), strict=True)),
            **totals(items),
            "percent": percent_string(percentages[key]),
        }
        for key, items in sorted(grouped.items())
    ]
    basis = {
        "employee_id": employee.pk,
        "date_from": date_from.isoformat(),
        "date_to": date_to.isoformat(),
        "rules": [
            rule_metadata(rule)
            for rule in sorted(
                {rule.pk: rule for rule in rules.values()}.values(), key=lambda rule: rule.pk
            )
        ],
        "periods": [
            {"id": period.pk, "revision": period.revision, "status": period.status}
            for period in periods
        ],
        "days": [{key: value for key, value in day.items() if key != "lines"} for day in days],
    }
    result = {**basis, "totals": totals(lines), "lines": lines, "groups": groups}

    def matches(item):
        return all(item[key] == value for key, value in filters.items() if value is not None)

    selected = [line for line in lines if matches(line)]
    return {
        **result,
        "preview": True,
        "rule_override": override is not None,
        "provisional": any(rule["provisional"] for rule in basis["rules"]),
        "input_hash": content_hash(
            {
                **basis,
                "days": [
                    {key: day[key] for key in ("work_date", "revision", "input_hash")}
                    for day in days
                ],
            }
        ),
        "result_hash": content_hash(result),
        "lines": selected,
        "groups": [group for group in groups if matches(group)],
        "filtered_totals": totals(selected),
    }


@transaction.atomic
def read_day(*, actor, work_date, employee_id=None):
    from apps.time_entries.selectors import day_summary
    from apps.time_entries.services import shared_security

    actor = shared_security(actor)
    employee = target_employee(actor, employee_id)
    lock_read_periods(work_date, work_date)
    return day_summary(actor, employee, work_date)
