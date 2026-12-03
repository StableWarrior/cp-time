from .models import User


def accounts():
    return User.objects.prefetch_related("groups").select_related("employee").order_by("id")


def account_access(user):
    from django.db.models import Q

    from common.dates import business_today

    today = business_today()
    scopes = user.manager_scopes.filter(valid_from__lte=today).filter(
        Q(valid_to__isnull=True) | Q(valid_to__gt=today)
    )
    return {"user": user, "scopes": scopes.select_related("department").order_by("department_id")}
