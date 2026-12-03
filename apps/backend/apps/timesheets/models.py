from calendar import monthrange
from datetime import date

from django.conf import settings
from django.db import models
from django.utils import timezone

from common.models import VersionedModel


class ReportingPeriod(VersionedModel):
    class Status(models.TextChoices):
        OPEN = "OPEN", "Открыт"
        CLOSED = "CLOSED", "Закрыт"

    month = models.DateField(unique=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    calculation_rule = models.ForeignKey(
        "calculations.CalculationRuleVersion", on_delete=models.PROTECT, null=True, blank=True
    )
    active_closure = models.ForeignKey(
        "PeriodClosure",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="active_periods",
    )
    closed_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="periods_closed",
    )

    class Meta:
        permissions = [("reopen_period", "Может повторно открывать закрытый период")]
        ordering = ["-month", "id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(month__day=1), name="period_first_day"),
            models.CheckConstraint(
                condition=models.Q(status__in=["OPEN", "CLOSED"]), name="period_status_valid"
            ),
        ]

    @property
    def end_date(self):
        return date(
            self.month.year, self.month.month, monthrange(self.month.year, self.month.month)[1]
        )

    def __str__(self):
        return self.month.strftime("%Y-%m")


class Timesheet(VersionedModel):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Черновик"
        PENDING_APPROVAL = "PENDING_APPROVAL", "На согласовании"
        RETURNED = "RETURNED", "Возвращён"
        APPROVED = "APPROVED", "Согласован"
        CLOSED = "CLOSED", "Закрыт"

    employee = models.ForeignKey("employees.Employee", on_delete=models.PROTECT)
    period = models.ForeignKey(ReportingPeriod, on_delete=models.PROTECT)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    approver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="assigned_timesheets",
    )
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="submitted_timesheets",
    )
    submitted_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="approved_timesheets",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    return_reason = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ["-period__month", "employee_id", "id"]
        constraints = [
            models.UniqueConstraint(fields=["employee", "period"], name="unique_employee_period"),
            models.CheckConstraint(
                condition=models.Q(
                    status__in=["DRAFT", "PENDING_APPROVAL", "RETURNED", "APPROVED", "CLOSED"]
                ),
                name="timesheet_status_valid",
            ),
        ]

    def __str__(self):
        return f"Employee {self.employee_id}, period {self.period_id}"


class PeriodClosure(models.Model):
    period = models.ForeignKey(ReportingPeriod, on_delete=models.PROTECT, related_name="closures")
    period_revision = models.PositiveBigIntegerField()
    rule_version = models.ForeignKey(
        "calculations.CalculationRuleVersion", on_delete=models.PROTECT
    )
    roster = models.JSONField()
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    reason = models.CharField(max_length=500)
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["period", "period_revision"], name="unique_period_closure_revision"
            )
        ]

    def __str__(self):
        return f"Period {self.period_id}, revision {self.period_revision}"


class PeriodReopening(models.Model):
    closure = models.OneToOneField(
        PeriodClosure, on_delete=models.PROTECT, related_name="reopening"
    )
    period_revision = models.PositiveBigIntegerField()
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    reason = models.CharField(max_length=500)
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    def __str__(self):
        return f"Reopened closure {self.closure_id}"
