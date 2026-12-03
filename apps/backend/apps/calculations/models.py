import hashlib
import json
from decimal import Decimal

from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from .engine import ENGINE_VERSION, Rules, factor_units


def content_hash(payload):
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()


def factor_field(default):
    return models.DecimalField(
        max_digits=9,
        decimal_places=6,
        default=Decimal(default),
        validators=[MinValueValidator(Decimal("0.000001")), MaxValueValidator(Decimal("100"))],
    )


class CalculationRuleVersion(models.Model):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Предварительная"
        APPROVED = "APPROVED", "Утверждена"
        RETIRED = "RETIRED", "Архивная"

    version = models.CharField(max_length=80, unique=True)
    description = models.TextField(blank=True, max_length=2000)
    engine_version = models.CharField(max_length=40, default=ENGINE_VERSION, editable=False)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    overtime_threshold_minutes = models.PositiveSmallIntegerField(
        default=120, validators=[MaxValueValidator(1440)]
    )
    regular_factor = factor_field("1")
    overtime_first_factor = factor_field("1.5")
    overtime_after_factor = factor_field("2")
    weekend_factor = factor_field("2")
    config_hash = models.CharField(max_length=64, editable=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        related_name="calculation_rules_created",
    )
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="calculation_rules_approved",
    )
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(overtime_threshold_minutes__lte=1440),
                name="calculation_threshold_range",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=["DRAFT", "APPROVED", "RETIRED"]),
                name="calculation_rule_status_valid",
            ),
            models.CheckConstraint(
                condition=~models.Q(status="APPROVED")
                | models.Q(approved_by__isnull=False, approved_at__isnull=False),
                name="approved_rule_has_approval",
            ),
            *[
                models.CheckConstraint(
                    condition=models.Q(**{f"{name}__gt": 0, f"{name}__lte": 100}),
                    name=f"calc_{name}_range",
                )
                for name in [
                    "regular_factor",
                    "overtime_first_factor",
                    "overtime_after_factor",
                    "weekend_factor",
                ]
            ],
        ]

    def __str__(self):
        return self.version

    def config(self):
        return {
            "engine_version": self.engine_version,
            "minute_scale": 6,
            "allocation": "PROPORTIONAL_LARGEST_REMAINDER",
            "overtime_threshold_minutes": self.overtime_threshold_minutes,
            **{
                name: format(getattr(self, name), ".6f")
                for name in [
                    "regular_factor",
                    "overtime_first_factor",
                    "overtime_after_factor",
                    "weekend_factor",
                ]
            },
        }

    def rules(self):
        if self.engine_version != ENGINE_VERSION:
            raise ValueError("Неизвестная версия расчётного алгоритма.")
        if content_hash(self.config()) != self.config_hash:
            raise ValueError("Конфигурация расчётной версии повреждена.")
        return Rules(
            self.overtime_threshold_minutes,
            factor_units(self.regular_factor),
            factor_units(self.overtime_first_factor),
            factor_units(self.overtime_after_factor),
            factor_units(self.weekend_factor),
        )


class DayCalculationCache(models.Model):
    day = models.ForeignKey("time_entries.EmployeeDay", on_delete=models.CASCADE)
    rule_version = models.ForeignKey(CalculationRuleVersion, on_delete=models.PROTECT)
    day_revision = models.PositiveBigIntegerField()
    input_hash = models.CharField(max_length=64)
    result_hash = models.CharField(max_length=64)
    payload = models.JSONField()
    calculated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["day", "rule_version"], name="unique_day_calculation_cache"
            )
        ]

    def __str__(self):
        return f"Day {self.day_id}, rule {self.rule_version_id}"


class CalculationSnapshot(models.Model):
    closure = models.ForeignKey(
        "timesheets.PeriodClosure", on_delete=models.PROTECT, related_name="snapshots"
    )
    timesheet = models.ForeignKey(
        "timesheets.Timesheet", on_delete=models.PROTECT, related_name="snapshots"
    )
    timesheet_revision = models.PositiveBigIntegerField()
    rule_version = models.ForeignKey(CalculationRuleVersion, on_delete=models.PROTECT)
    input_hash = models.CharField(max_length=64)
    result_hash = models.CharField(max_length=64)
    payload = models.JSONField()
    department_ids = ArrayField(models.BigIntegerField(), default=list)
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["closure", "timesheet"], name="unique_closure_timesheet_snapshot"
            )
        ]

    def __str__(self):
        return f"Snapshot {self.pk}, timesheet {self.timesheet_id}"
