from django.db import models


class Role(models.TextChoices):
    EMPLOYEE = "EMPLOYEE", "Сотрудник"
    MANAGER = "MANAGER", "Руководитель"
    ACCOUNTANT = "ACCOUNTANT", "Бухгалтер"
    ADMIN = "ADMIN", "Администратор"


def roles_for(user):
    if not user or not user.is_authenticated or not user.is_active:
        return set()
    return set(user.groups.filter(name__in=Role.values).values_list("name", flat=True))
