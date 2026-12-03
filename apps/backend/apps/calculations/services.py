from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.audit.services import record
from common.errors import Conflict
from common.mutations import begin_change

from .models import CalculationRuleVersion, DayCalculationCache, content_hash
from .selectors import calculate_day


def recalculate_day(day, rule):
    # Caller owns security/period/day locks; failures roll the entire mutation back.
    payload = calculate_day(day.employee, day.work_date, rule)
    DayCalculationCache.objects.update_or_create(
        day=day,
        rule_version=rule,
        defaults={
            "day_revision": day.revision,
            "input_hash": payload["input_hash"],
            "result_hash": payload["result_hash"],
            "payload": payload,
        },
    )
    return payload


@transaction.atomic
def create_rule(*, actor, reason, correlation_id=None, **values):
    begin_change(actor, reason)
    rule = CalculationRuleVersion(created_by=actor, **values)
    rule.config_hash = content_hash(rule.config())
    rule.rules()
    rule.full_clean()
    rule.save()
    record(
        actor=actor,
        action="calculation_rule.created",
        object_type=rule._meta.label,
        object_id=rule.pk,
        before={},
        after={
            "id": rule.pk,
            "version": rule.version,
            "status": rule.status,
            "config_hash": rule.config_hash,
            "config": rule.config(),
        },
        reason=reason,
        correlation_id=correlation_id,
    )
    return rule


@transaction.atomic
def approve_rule(*, actor, pk, expected_config_hash, reason, correlation_id=None):
    begin_change(actor, reason)
    rule = CalculationRuleVersion.objects.select_for_update().filter(pk=pk).first()
    if rule is None:
        raise NotFound()
    if rule.status != rule.Status.DRAFT or rule.config_hash != expected_config_hash:
        raise Conflict("Версия уже утверждена или хеш конфигурации не совпадает.")
    rule.rules()
    before = {"status": rule.status, "config_hash": rule.config_hash}
    rule.status, rule.approved_by, rule.approved_at = rule.Status.APPROVED, actor, timezone.now()
    rule.save(update_fields=["status", "approved_by", "approved_at"])
    record(
        actor=actor,
        action="calculation_rule.approved",
        object_type=rule._meta.label,
        object_id=rule.pk,
        before=before,
        after={
            "status": rule.status,
            "config_hash": rule.config_hash,
            "approved_by_id": actor.pk,
            "approved_at": rule.approved_at.isoformat(),
        },
        reason=reason,
        correlation_id=correlation_id,
    )
    return rule
