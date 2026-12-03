from django.db.models import Prefetch, Q

from apps.accounts.roles import Role, roles_for
from apps.departments.selectors import managed_department_ids
from common.dates import business_today

from .models import Employee, EmployeeAssignmentHistory


def visible_employees(user, *, as_of=None):
    date = as_of or business_today()
    assignments = (
        EmployeeAssignmentHistory.objects.filter(valid_from__lte=date)
        .filter(Q(valid_to__isnull=True) | Q(valid_to__gt=date))
        .select_related("department", "position")
    )
    queryset = Employee.objects.select_related("person").prefetch_related(
        Prefetch("assignments", queryset=assignments, to_attr="effective_assignments")
    )
    roles = roles_for(user)
    if roles & {Role.ADMIN, Role.ACCOUNTANT}:
        return queryset
    if Role.MANAGER in roles:
        employee_ids = assignments.filter(department_id__in=managed_department_ids(user)).values(
            "employee_id"
        )
        return queryset.filter(Q(user=user) | Q(pk__in=employee_ids))
    if Role.EMPLOYEE in roles:
        return queryset.filter(user=user)
    return queryset.none()


def can_approve_employee(user, employee):
    """Assignment gate only; future Timesheet services must also check revision/state/period."""
    if employee.user_id == user.pk or Role.MANAGER not in roles_for(user):
        return False
    today = business_today()
    return (
        employee.assignments.filter(
            department_id__in=managed_department_ids(user), valid_from__lte=today
        )
        .filter(Q(valid_to__isnull=True) | Q(valid_to__gt=today))
        .exists()
    )


def visible_assignments(user, employee):
    queryset = employee.assignments.all()
    if employee.user_id == user.pk or roles_for(user) & {Role.ADMIN, Role.ACCOUNTANT}:
        return queryset
    return queryset.filter(department_id__in=managed_department_ids(user))
