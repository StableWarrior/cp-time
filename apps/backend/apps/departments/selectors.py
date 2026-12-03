from django.db.models import Q

from common.dates import business_today

from .models import Department, ManagerScope


def managed_department_ids(user):
    today = business_today()
    scopes = ManagerScope.objects.filter(manager=user, valid_from__lte=today).filter(
        Q(valid_to__isnull=True) | Q(valid_to__gt=today)
    )
    allowed = set(scopes.values_list("department_id", flat=True))
    frontier = set(scopes.filter(include_descendants=True).values_list("department_id", flat=True))
    visited = set()
    while frontier:
        visited |= frontier
        children = set(
            Department.objects.filter(parent_id__in=frontier).values_list("id", flat=True)
        )
        allowed |= children
        frontier = children - visited
    return allowed
