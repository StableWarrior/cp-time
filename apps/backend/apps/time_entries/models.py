from django.conf import settings
from django.db import models

from common.models import VersionedModel


class TimeEntryPolicy(VersionedModel):
    allow_unallocated_service = models.BooleanField(default=False)
    allow_unallocated_concessionaire = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(pk=1), name="time_entry_policy_singleton")
        ]

    def __str__(self):
        return "Time entry policy"


class EmployeeDay(VersionedModel):
    revision = models.PositiveBigIntegerField(default=0)
    employee = models.ForeignKey("employees.Employee", on_delete=models.PROTECT)
    work_date = models.DateField()

    class Meta:
        ordering = ["work_date", "id"]
        constraints = [
            models.UniqueConstraint(fields=["employee", "work_date"], name="unique_employee_day")
        ]

    def __str__(self):
        return f"Employee {self.employee_id}: {self.work_date}"


class TimeEntry(VersionedModel):
    timesheet = models.ForeignKey(
        "timesheets.Timesheet", on_delete=models.PROTECT, related_name="entries"
    )
    day = models.ForeignKey(EmployeeDay, on_delete=models.PROTECT, related_name="entries")
    assignment = models.ForeignKey("employees.EmployeeAssignmentHistory", on_delete=models.PROTECT)
    service = models.ForeignKey(
        "directories.Service", on_delete=models.PROTECT, null=True, blank=True
    )
    concessionaire = models.ForeignKey(
        "directories.Concessionaire", on_delete=models.PROTECT, null=True, blank=True
    )
    work_type = models.ForeignKey("directories.WorkType", on_delete=models.PROTECT)
    rate_type = models.ForeignKey("directories.RateType", on_delete=models.PROTECT)
    duration_minutes = models.PositiveSmallIntegerField()
    comment = models.TextField(blank=True, max_length=2000)
    source = models.CharField(
        max_length=10, choices=[("manual", "Самостоятельно"), ("manager", "За сотрудника")]
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_time_entries"
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="updated_time_entries"
    )
    is_deleted = models.BooleanField(default=False)
    deleted_at = models.DateTimeField(null=True, blank=True)
    labels = models.JSONField(default=dict)

    class Meta:
        ordering = ["-day__work_date", "id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(duration_minutes__gte=1, duration_minutes__lte=1440),
                name="time_entry_minutes_range",
            )
        ]
        indexes = [models.Index(fields=["day", "is_deleted"])]

    def __str__(self):
        return f"Time entry {self.pk}"


class TimeEntryRevision(models.Model):
    entry = models.ForeignKey(TimeEntry, on_delete=models.PROTECT, related_name="history")
    revision = models.PositiveBigIntegerField()
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    payload = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["entry_id", "revision"]
        constraints = [
            models.UniqueConstraint(fields=["entry", "revision"], name="unique_time_entry_revision")
        ]

    def __str__(self):
        return f"Entry {self.entry_id}, revision {self.revision}"


class IdempotencyRequest(models.Model):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    route = models.CharField(max_length=100)
    key = models.UUIDField()
    request_hash = models.CharField(max_length=64)
    response = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["actor", "route", "key"], name="unique_actor_route_idempotency"
            )
        ]

    def __str__(self):
        return f"Idempotency request {self.pk}"
