from django.conf import settings
from django.db import models
from django.utils import timezone


class TimesheetApproval(models.Model):
    class Decision(models.TextChoices):
        ASSIGNED = "ASSIGNED", "Назначен согласующий"
        SUBMITTED = "SUBMITTED", "Отправлен"
        APPROVED = "APPROVED", "Согласован"
        RETURNED = "RETURNED", "Возвращён"
        CLOSED = "CLOSED", "Закрыт"
        REOPENED = "REOPENED", "Повторно открыт"

    timesheet = models.ForeignKey(
        "timesheets.Timesheet", on_delete=models.PROTECT, related_name="decisions"
    )
    timesheet_revision = models.PositiveBigIntegerField()
    input_revision = models.PositiveBigIntegerField()
    decision = models.CharField(max_length=12, choices=Decision.choices)
    before_status = models.CharField(max_length=20)
    after_status = models.CharField(max_length=20)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    reason = models.CharField(max_length=500)
    payload = models.JSONField(default=dict)
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["timesheet", "timesheet_revision"],
                name="unique_timesheet_decision_revision",
            )
        ]

    def __str__(self):
        return f"Timesheet {self.timesheet_id}: {self.decision}, revision {self.timesheet_revision}"
