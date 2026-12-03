"""Scoped report reads; closed months exclusively use their active immutable snapshots."""

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.accounts.roles import Role, roles_for
from apps.calculations.models import content_hash
from apps.calculations.selectors import lock_read_periods
from apps.employees.models import EmployeeAssignmentHistory
from apps.time_entries.models import TimeEntry
from apps.time_entries.serializers import EntrySerializer
from apps.time_entries.services import shared_security
from apps.timesheets.models import ReportingPeriod
from apps.timesheets.selectors import visible_snapshots, visible_timesheets
from common.errors import Conflict

from .dataset import build_groups, calendar_days, summarize

MAX_ENTRIES = 20000
MAX_SHEETS = 1000


@transaction.atomic
def monthly_report(
    *,
    actor,
    month,
    page=1,
    page_size=10,
    search="",
    status=None,
    employee_id=None,
    _full=False,
    _allow_empty_employee=False,
    **filters,
):
    actor = shared_security(actor)
    if not roles_for(actor) & {Role.ADMIN, Role.ACCOUNTANT, Role.MANAGER}:
        raise PermissionDenied()
    periods = lock_read_periods(month, month)
    period = periods[0] if periods else None
    days = calendar_days(month)
    query = (
        visible_timesheets(actor).filter(period=period)
        if period
        else visible_timesheets(actor).none()
    )
    if employee_id is not None:
        query = query.filter(employee_id=employee_id)
        if not query.exists() and not _allow_empty_employee:
            raise NotFound()
    if status:
        query = query.filter(status=status)
    assignments = (
        EmployeeAssignmentHistory.objects.filter(
            employee_id__in=query.values("employee_id"), valid_from__lte=days[-1]["date"]
        )
        .filter(Q(valid_to__isnull=True) | Q(valid_to__gt=month))
        .select_related("department", "position")
    )
    if "department_id" in filters:
        query = query.filter(
            employee_id__in=assignments.filter(department_id=filters["department_id"]).values(
                "employee_id"
            )
        )
    if query.count() > MAX_SHEETS:
        raise ValidationError("Слишком много табелей. Уточните подразделение или сотрудника.")
    sheets = list(query.order_by("employee__personnel_number", "id"))
    assignment_map = {
        assignment.pk: assignment
        for assignment in assignments.filter(
            employee_id__in=[sheet.employee_id for sheet in sheets]
        )
    }
    closed = bool(period and period.status == ReportingPeriod.Status.CLOSED)
    snapshots = {}
    if closed:
        source_count = 0
        snapshot_query = visible_snapshots(actor).filter(
            closure_id=period.active_closure_id, timesheet_id__in=[sheet.pk for sheet in sheets]
        )
        for snapshot in snapshot_query.iterator(chunk_size=10):
            if snapshot.payload.get("format_version") != 1:
                raise Conflict(
                    "Версия снимка отчёта не поддерживается.", code="report_snapshot_version"
                )
            source_count += len(snapshot.payload["source"]["entries"])
            if source_count > MAX_ENTRIES:
                raise ValidationError(
                    "Слишком много записей. Уточните подразделение или сотрудника."
                )
            snapshots[snapshot.timesheet_id] = snapshot
    source_entries = {}
    if not closed:
        entries = (
            TimeEntry.objects.filter(timesheet__in=sheets, is_deleted=False)
            .select_related("day")
            .order_by("id")
        )
        if "department_id" in filters:
            entries = entries.filter(assignment__department_id=filters["department_id"])
        if entries.count() > MAX_ENTRIES:
            raise ValidationError("Слишком много записей. Уточните подразделение или сотрудника.")
        for entry in entries:
            source_entries.setdefault(entry.timesheet_id, []).append(
                dict(EntrySerializer(entry).data)
            )
    prepared = []
    evidence = []
    total_entries = 0
    for sheet in sheets:
        if closed:
            snapshot = snapshots.get(sheet.pk)
            if snapshot is None:
                raise Conflict("Активный снимок табеля недоступен.", code="report_snapshot_missing")
            source = snapshot.payload["source"]["entries"]
            person = snapshot.payload["employee"]
            employee_name, personnel_number = person["full_name"], person["personnel_number"]
            evidence.append({"snapshot_id": snapshot.pk, "hash": snapshot.result_hash})
        else:
            source = source_entries.get(sheet.pk, [])
            employee_name, personnel_number = (
                sheet.employee.person.full_name,
                sheet.employee.personnel_number,
            )
            evidence.append({"sheet_id": sheet.pk, "revision": sheet.revision})
        if not all(
            word in f"{employee_name} {personnel_number}".casefold()
            for word in search.casefold().split()
        ):
            continue
        normalized = []
        for entry in source:
            assignment = assignment_map.get(entry["assignment_id"])
            if assignment is None:
                raise Conflict(
                    "Назначение из отчётных данных недоступно.", code="report_assignment_missing"
                )
            if "department_id" in filters and assignment.department_id != filters["department_id"]:
                continue
            normalized.append({**entry, "department_id": assignment.department_id})
        total_entries += len(normalized)
        if total_entries > MAX_ENTRIES:
            raise ValidationError("Слишком много записей. Уточните подразделение или сотрудника.")
        prepared.append(
            {
                "meta": {
                    "employee_id": sheet.employee_id,
                    "employee_name": employee_name,
                    "personnel_number": personnel_number,
                    "timesheet_id": sheet.pk,
                    "status": sheet.status,
                    "revision": sheet.revision,
                },
                "entries": normalized,
                "assignments": [
                    {
                        "id": row.pk,
                        "department_id": row.department_id,
                        "department_name": row.department_name_snapshot or row.department.name,
                        "position_name": row.position_name_snapshot or row.position.name,
                    }
                    for row in assignment_map.values()
                    if row.employee_id == sheet.employee_id
                ],
            }
        )
    groups, entries = build_groups(prepared, days, filters)
    employee_ids = list(dict.fromkeys(group["employee_id"] for group in groups))
    count = len(employee_ids)
    if page > max(1, (count + page_size - 1) // page_size):
        raise NotFound("Страница отчёта не найдена.")
    page_ids = set(
        employee_ids if _full else employee_ids[(page - 1) * page_size : page * page_size]
    )
    page_groups = [group for group in groups if group["employee_id"] in page_ids]
    basis = {
        "month": month.isoformat(),
        "period_revision": period.revision if period else None,
        "source": evidence,
        "filters": filters,
        "search": search,
        "status": status,
        "employee_id": employee_id,
    }
    return {
        "format_version": "MONTHLY_ACTUAL_V1",
        "title": "ГРАФИК РАБОТЫ",
        "month": month,
        "period_id": period.pk if period else None,
        "period_status": period.status if period else None,
        "closure_id": period.active_closure_id if period else None,
        "source": "snapshot" if closed else "live",
        "preview": not closed,
        "generated_at": timezone.now(),
        "input_hash": content_hash({**basis, "groups": groups, "entries": entries}),
        "days": days,
        "count": count,
        "page": page,
        "page_size": page_size,
        **summarize(groups, days),
        "page_total": summarize(page_groups, days)["total"],
        "groups": page_groups,
        "entries": [entry for entry in entries if entry["employee_id"] in page_ids],
    }
