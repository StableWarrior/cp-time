from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.audit.services import record
from apps.calculations.models import CalculationRuleVersion
from apps.calculations.selectors import default_rule
from common.mutations import begin_change

from .models import ReportingPeriod
from .serializers import PeriodSerializer


@transaction.atomic
def create_period(*, actor, month, reason, calculation_rule_id=None, correlation_id=None):
    begin_change(actor, reason)
    rule = (
        default_rule()
        if calculation_rule_id is None
        else CalculationRuleVersion.objects.filter(pk=calculation_rule_id).first()
    )
    if rule is None or rule.status == CalculationRuleVersion.Status.RETIRED:
        raise ValidationError({"calculation_rule_id": ["Выберите существующую неархивную версию."]})
    rule.rules()
    period = ReportingPeriod(month=month, calculation_rule=rule)
    period.full_clean()
    period.save()
    record(
        actor=actor,
        action="period.created",
        object_type=period._meta.label,
        object_id=period.pk,
        before={},
        after=dict(PeriodSerializer(period).data),
        reason=reason,
        correlation_id=correlation_id,
    )
    return period
