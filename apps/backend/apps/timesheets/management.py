"""Read-only management helpers; mutations still enforce all workflow guards."""

from collections import Counter

from django.db import transaction
from rest_framework.exceptions import NotFound

from apps.accounts.models import User
from apps.accounts.roles import Role
from apps.accounts.services import require_admin
from apps.calculations.selectors import default_rule, lock_read_periods
from apps.time_entries.services import shared_security
from common.dates import business_today

from .models import ReportingPeriod, Timesheet
from .permissions import eligible_approver, require_period_operator
from .selectors import expected_employees, visible_timesheets


@transaction.atomic
def approver_options(*, actor, pk, search=""):
    actor = shared_security(actor)
    require_admin(actor)
    sheet = visible_timesheets(actor).filter(pk=pk).first()
    if sheet is None:
        raise NotFound()
    candidates = (
        User.objects.filter(is_active=True, groups__name__in=[Role.ADMIN, Role.MANAGER])
        .distinct()
        .order_by("username", "pk")
    )
    if search:
        candidates = candidates.filter(username__icontains=search)
    return [
        {"id": user.pk, "name": user.username}
        for user in candidates
        if eligible_approver(user, sheet)
    ]


@transaction.atomic
def period_readiness(*, actor, pk):
    actor = shared_security(actor)
    require_period_operator(actor)
    period = ReportingPeriod.objects.filter(pk=pk).first()
    if period is None:
        raise NotFound()
    period = lock_read_periods(period.month, period.month)[0]
    expected = set(expected_employees(period).values_list("id", flat=True))
    rows = list(Timesheet.objects.filter(period=period).values("employee_id", "status"))
    prepared = {row["employee_id"] for row in rows}
    counts = Counter(row["status"] for row in rows)
    rule = period.calculation_rule or default_rule()
    blockers = []
    if period.status != period.Status.OPEN:
        blockers.append("Месяц уже закрыт.")
    if period.end_date >= business_today():
        blockers.append("Закрытие доступно после окончания месяца.")
    if rule.status != rule.Status.APPROVED:
        blockers.append("Версия расчётных правил ещё не утверждена.")
    if not expected or expected != prepared:
        blockers.append("Подготовьте полный состав табелей месяца.")
    if any(row["status"] != Timesheet.Status.APPROVED for row in rows):
        blockers.append("Сначала согласуйте все табели месяца.")
    return {
        "period": period,
        "rule": rule,
        "expected_count": len(expected),
        "prepared_count": len(prepared),
        "missing_count": len(expected - prepared),
        "unexpected_count": len(prepared - expected),
        "counts": {status: counts[status] for status in Timesheet.Status.values},
        "blockers": blockers,
    }
