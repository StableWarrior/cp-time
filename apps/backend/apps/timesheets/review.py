"""Read models for reviewing a monthly sheet; calculations remain in calculations."""

from datetime import date

from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404

from apps.accounts.roles import Role, roles_for
from apps.calculations.selectors import lock_read_periods, preview
from apps.time_entries.models import TimeEntry
from apps.time_entries.selectors import day_summary
from apps.time_entries.services import shared_security

from .models import ReportingPeriod, Timesheet
from .permissions import eligible_approver
from .selectors import visible_timesheets


def review_access(actor, sheet):
    result = {"can_approve": False, "can_return": False, "reason": ""}
    if sheet.period.status == ReportingPeriod.Status.CLOSED:
        result["reason"] = "Период закрыт. Доступен только просмотр."
    elif sheet.status == Timesheet.Status.PENDING_APPROVAL:
        if sheet.approver_id != actor.pk:
            result["reason"] = "Решение может принять только назначенный согласующий."
        elif not eligible_approver(actor, sheet):
            result["reason"] = "Самосогласование запрещено; нужны полномочия на весь месяц."
        else:
            result.update(can_approve=True, can_return=True)
    elif sheet.status == Timesheet.Status.APPROVED:
        result["can_return"] = bool(roles_for(actor) & {Role.ADMIN, Role.ACCOUNTANT})
        result["reason"] = "Табель уже согласован."
    elif sheet.status == Timesheet.Status.RETURNED:
        result["reason"] = "Табель ожидает исправлений и повторной отправки сотрудником."
    else:
        result["reason"] = "Сотрудник ещё не отправил табель на согласование."
    return result


def month_assignments(sheet):
    return (
        sheet.employee.assignments.filter(valid_from__lte=sheet.period.end_date)
        .filter(Q(valid_to__isnull=True) | Q(valid_to__gt=sheet.period.month))
        .select_related("department", "schedule")
    )


def department_names(sheet):
    return list(
        dict.fromkeys(
            assignment.department_name_snapshot or assignment.department.name
            for assignment in month_assignments(sheet).order_by("valid_from", "id")
        )
    )


@transaction.atomic
def sheet_review(*, actor, pk, page=1):
    actor = shared_security(actor)
    sheet = get_object_or_404(visible_timesheets(actor), pk=pk)
    lock_read_periods(sheet.period.month, sheet.period.end_date)
    # A transition may have completed while the shared period lock was pending.
    sheet = get_object_or_404(visible_timesheets(actor), pk=pk)
    calculation = preview(
        actor=actor,
        employee_id=sheet.employee_id,
        date_from=sheet.period.month,
        date_to=sheet.period.end_date,
    )
    entries = (
        TimeEntry.objects.filter(timesheet=sheet, is_deleted=False)
        .select_related("day")
        .order_by("day__work_date", "id")
    )
    count = entries.count()
    from rest_framework.exceptions import NotFound

    if page > max(1, (count + 19) // 20):
        raise NotFound("Страница записей не найдена.")
    return {
        "timesheet": sheet,
        "access": review_access(actor, sheet),
        "department_names": department_names(sheet),
        "calculation": calculation,
        "days": [
            day_summary(
                actor, sheet.employee, date.fromisoformat(day["work_date"]), calculation=day
            )
            for day in calculation["days"]
        ],
        "entries": {
            "count": count,
            "page": page,
            "page_size": 20,
            "results": list(entries[(page - 1) * 20 : page * 20]),
        },
    }
