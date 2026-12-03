from django.db.models import Q

from apps.accounts.roles import Role, roles_for
from apps.departments.models import Department
from apps.departments.selectors import managed_department_ids
from apps.employees.models import NaturalPerson
from apps.employees.selectors import visible_employees


def visible_catalog(model, user):
    roles = roles_for(user)
    if not roles:
        return model.objects.none()
    if model is NaturalPerson and Role.ADMIN not in roles:
        return model.objects.filter(pk__in=visible_employees(user).values("person_id"))
    if model is Department and not roles & {Role.ADMIN, Role.ACCOUNTANT}:
        # Include current own assignment; old assignments do not expand present access.
        from apps.employees.models import EmployeeAssignmentHistory
        from common.dates import business_today

        ids = set(
            EmployeeAssignmentHistory.objects.filter(
                employee__user=user, valid_from__lte=business_today()
            )
            .filter(Q(valid_to__isnull=True) | Q(valid_to__gt=business_today()))
            .values_list("department_id", flat=True)
        )
        if Role.MANAGER in roles:
            ids |= managed_department_ids(user)
        return model.objects.filter(pk__in=ids)
    return model.objects.all()
