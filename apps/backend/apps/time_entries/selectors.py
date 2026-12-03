from django.db.models import Q
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.accounts.roles import Role, roles_for
from apps.departments.selectors import managed_department_ids
from apps.employees.models import Employee

from .models import EmployeeDay, TimeEntry


def assignment_on(employee, work_date):
    return (
        employee.assignments.filter(valid_from__lte=work_date)
        .filter(Q(valid_to__isnull=True) | Q(valid_to__gt=work_date))
        .select_related("department", "position", "schedule")
        .first()
    )


def target_employee(actor, employee_id=None, *, write=False):
    roles = roles_for(actor)
    if not roles:
        raise PermissionDenied()
    query = Employee.objects.select_related("person")
    employee = (
        query.filter(pk=employee_id) if employee_id is not None else query.filter(user=actor)
    ).first()
    if employee is None:
        raise NotFound("Сотрудник не найден.")
    if employee.user_id != actor.pk:
        if write and not roles & {Role.ADMIN, Role.MANAGER}:
            raise PermissionDenied()
        if not roles & {Role.ADMIN, Role.ACCOUNTANT, Role.MANAGER}:
            raise NotFound()
    return employee


def authorize_date(actor, employee, work_date, *, write=False):
    roles = roles_for(actor)
    assignment = assignment_on(employee, work_date)
    own = employee.user_id == actor.pk
    if not roles:
        raise PermissionDenied()
    if not own and (Role.ADMIN not in roles) and not (not write and Role.ACCOUNTANT in roles):
        if Role.MANAGER not in roles:
            raise PermissionDenied() if write else NotFound()
        if assignment is None or assignment.department_id not in managed_department_ids(actor):
            raise NotFound()
    if write:
        if not employee.is_active or not employee.person.is_active:
            raise ValidationError("Сотрудник или физлицо архивированы.")
        if work_date < employee.start_date or (employee.end_date and work_date > employee.end_date):
            raise ValidationError({"work_date": ["Дата вне срока трудоустройства."]})
        if assignment is None:
            raise ValidationError({"work_date": ["На эту дату нет кадрового назначения."]})
    return assignment


def visible_entries(actor, *, include_deleted=False):
    queryset = TimeEntry.objects.all().select_related(
        "day", "timesheet", "timesheet__period", "assignment"
    )
    if not include_deleted:
        queryset = queryset.filter(is_deleted=False)
    roles = roles_for(actor)
    if roles & {Role.ADMIN, Role.ACCOUNTANT}:
        return queryset
    if Role.MANAGER in roles:
        return queryset.filter(
            Q(day__employee__user=actor)
            | Q(assignment__department_id__in=managed_department_ids(actor))
        )
    if Role.EMPLOYEE in roles:
        return queryset.filter(day__employee__user=actor)
    return queryset.none()


def day_summary(actor, employee, work_date, calculation=None):
    from apps.calculations.selectors import calculate_day

    assignment = authorize_date(actor, employee, work_date)
    day = EmployeeDay.objects.filter(employee=employee, work_date=work_date).first()
    calculation = calculation if calculation is not None else calculate_day(employee, work_date)
    total = calculation["total_minutes"]
    norm = assignment.schedule.daily_norm_minutes if assignment and assignment.schedule else None
    warnings = (
        ["schedule_not_set"]
        if norm is None
        else ["below_norm"]
        if total < norm
        else ["above_norm"]
        if total > norm
        else []
    )
    return {
        "employee_id": employee.pk,
        "work_date": work_date.isoformat(),
        "revision": day.revision if day else 0,
        "total_minutes": total,
        "norm_minutes": norm,
        "warnings": warnings,
        "weighted_minutes": calculation["weighted_minutes"],
        "calculation_rule_id": calculation["rule"]["id"],
        "calculation_rule_version": calculation["rule"]["version"],
        "calculation_rule_status": calculation["rule"]["status"],
        "provisional": calculation["rule"]["provisional"],
        "input_hash": calculation["input_hash"],
        "result_hash": calculation["result_hash"],
    }
