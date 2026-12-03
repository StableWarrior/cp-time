from django.db.models import DateField, Exists, F, Func, OuterRef, Q

from apps.accounts.roles import Role, roles_for
from apps.departments.selectors import managed_department_ids
from apps.employees.models import Employee, EmployeeAssignmentHistory

from .models import Timesheet


def visible_timesheets(actor):
    query = Timesheet.objects.select_related("period", "employee__person")
    roles = roles_for(actor)
    if roles & {Role.ADMIN, Role.ACCOUNTANT}:
        return query
    if not roles:
        return query.none()
    if Role.MANAGER in roles:
        query = query.annotate(
            _next_month=Func(
                F("period__month"),
                template="(%(expressions)s + INTERVAL '1 month')",
                output_field=DateField(),
            )
        )
        assignments = EmployeeAssignmentHistory.objects.filter(
            employee_id=OuterRef("employee_id"), valid_from__lt=OuterRef("_next_month")
        ).filter(Q(valid_to__isnull=True) | Q(valid_to__gt=OuterRef("period__month")))
        return query.filter(
            Q(employee__user=actor)
            | (
                Exists(assignments)
                & ~Exists(assignments.exclude(department_id__in=managed_department_ids(actor)))
            )
        )
    return query.filter(employee__user=actor)


def expected_employees(period):
    # Archive flags do not erase an employment interval from a historical roster.
    return (
        Employee.objects.filter(start_date__lte=period.end_date)
        .filter(Q(end_date__isnull=True) | Q(end_date__gte=period.month))
        .order_by("id")
    )


def full_month_scope(actor, employee, period):
    assignments = employee.assignments.filter(valid_from__lte=period.end_date).filter(
        Q(valid_to__isnull=True) | Q(valid_to__gt=period.month)
    )
    return (
        assignments.exists()
        and not assignments.exclude(department_id__in=managed_department_ids(actor)).exists()
    )


def visible_snapshots(actor):
    from apps.calculations.models import CalculationSnapshot

    from .models import PeriodReopening

    query = CalculationSnapshot.objects.filter(timesheet__in=visible_timesheets(actor)).annotate(
        superseded=Exists(PeriodReopening.objects.filter(closure_id=OuterRef("closure_id")))
    )
    if Role.MANAGER in roles_for(actor) and not roles_for(actor) & {Role.ADMIN, Role.ACCOUNTANT}:
        query = query.filter(
            Q(timesheet__employee__user=actor)
            | Q(department_ids__contained_by=list(managed_department_ids(actor)))
        )
    return query
