from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateRangeField, RangeOperators
from django.db import models

from apps.directories.models import Catalog
from common.models import VersionedModel


class WorkSchedule(Catalog):
    timezone = models.CharField(max_length=64, default="Asia/Vladivostok")
    daily_norm_minutes = models.PositiveSmallIntegerField(default=480)

    class Meta(Catalog.Meta):
        constraints = [
            models.CheckConstraint(
                condition=models.Q(daily_norm_minutes__gte=1, daily_norm_minutes__lte=1440),
                name="schedule_daily_norm_range",
            )
        ]


class NaturalPerson(VersionedModel):
    last_name = models.CharField(max_length=100)
    first_name = models.CharField(max_length=100)
    middle_name = models.CharField(max_length=100, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["last_name", "first_name", "id"]

    def __str__(self):
        return self.full_name

    @property
    def full_name(self):
        return " ".join(filter(None, [self.last_name, self.first_name, self.middle_name]))


class Employee(VersionedModel):
    person = models.ForeignKey(NaturalPerson, on_delete=models.PROTECT)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="employee",
    )
    personnel_number = models.CharField(max_length=40, unique=True)
    is_active = models.BooleanField(default=True)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True, max_length=2000)

    class Meta:
        ordering = ["personnel_number", "id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_date__isnull=True)
                | models.Q(end_date__gte=models.F("start_date")),
                name="employee_dates_ordered",
            )
        ]

    def __str__(self):
        return self.personnel_number


class EmployeeAssignmentHistory(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="assignments")
    department = models.ForeignKey("departments.Department", on_delete=models.PROTECT)
    position = models.ForeignKey("directories.Position", on_delete=models.PROTECT)
    schedule = models.ForeignKey(WorkSchedule, on_delete=models.PROTECT, null=True, blank=True)
    department_name_snapshot = models.CharField(max_length=250, blank=True)
    position_name_snapshot = models.CharField(max_length=250, blank=True)
    valid_from = models.DateField()
    valid_to = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["valid_from", "id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(valid_to__isnull=True)
                | models.Q(valid_to__gt=models.F("valid_from")),
                name="assignment_dates_ordered",
            ),
            ExclusionConstraint(
                name="employee_assignments_do_not_overlap",
                expressions=[
                    ("employee", RangeOperators.EQUAL),
                    (
                        models.Func(
                            "valid_from",
                            "valid_to",
                            function="DATERANGE",
                            output_field=DateRangeField(),
                        ),
                        RangeOperators.OVERLAPS,
                    ),
                ],
            ),
        ]

    def __str__(self):
        return f"Employee {self.employee_id} from {self.valid_from}"
