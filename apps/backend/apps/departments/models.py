from django.conf import settings
from django.db import models

from common.dates import business_today
from common.models import VersionedModel


class Department(VersionedModel):
    code = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=250)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code", "id"]
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(pk=models.F("parent_id")), name="department_not_self_parent"
            )
        ]

    def __str__(self):
        return self.name


class ManagerScope(models.Model):
    manager = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="manager_scopes"
    )
    department = models.ForeignKey(Department, on_delete=models.PROTECT)
    include_descendants = models.BooleanField(default=False)
    valid_from = models.DateField(default=business_today)
    valid_to = models.DateField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["manager", "department", "valid_from"], name="unique_manager_scope_start"
            ),
            models.CheckConstraint(
                condition=models.Q(valid_to__isnull=True)
                | models.Q(valid_to__gt=models.F("valid_from")),
                name="manager_scope_dates_ordered",
            ),
        ]

    def __str__(self):
        return f"Manager {self.manager_id}, department {self.department_id}"
