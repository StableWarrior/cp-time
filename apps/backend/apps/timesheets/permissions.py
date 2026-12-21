from django.contrib.auth.models import Permission
from django.db.models import Q
from rest_framework.exceptions import PermissionDenied

from apps.accounts.roles import Role, roles_for
from apps.employees.models import Employee

from .selectors import full_month_scope


def require_period_operator(actor):
    if not roles_for(actor) & {Role.ADMIN, Role.ACCOUNTANT}:
        raise PermissionDenied()


def can_reopen(actor):
    # No automatic superuser bypass and no implicit grant from a business role.
    return (
        bool(roles_for(actor) & {Role.ADMIN, Role.ACCOUNTANT})
        and Permission.objects.filter(
            Q(user=actor) | Q(group__user=actor),
            content_type__app_label="timesheets",
            content_type__model="reportingperiod",
            codename="reopen_period",
        ).exists()
    )


def eligible_approver(actor, sheet):
    if actor.pk in {sheet.employee.user_id, sheet.submitted_by_id}:
        return False
    if Employee.objects.filter(user_id=actor.pk, person_id=sheet.employee.person_id).exists():
        return False
    roles = roles_for(actor)
    return Role.ADMIN in roles or (
        Role.MANAGER in roles and full_month_scope(actor, sheet.employee, sheet.period)
    )


def can_direct_approve(actor, sheet):
    # Прямое согласование без отправки: руководитель может согласовать и свой табель.
    if sheet.employee.user_id == actor.pk:
        return Role.MANAGER in roles_for(actor)
    return eligible_approver(actor, sheet)


def require_approver(actor, sheet):
    if sheet.approver_id != actor.pk or not eligible_approver(actor, sheet):
        raise PermissionDenied("Требуется назначенный согласующий; самосогласование запрещено.")
