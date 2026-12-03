from decimal import Decimal

from rest_framework import serializers

from apps.time_entries.serializers import MinutesField
from common.serializers import StrictSerializer

from .models import CalculationRuleVersion


class ExactFactorField(serializers.DecimalField):
    def __init__(self, **kwargs):
        super().__init__(
            max_digits=9,
            decimal_places=6,
            min_value=Decimal("0.000001"),
            max_value=Decimal("100"),
            **kwargs,
        )

    def to_internal_value(self, data):
        if not isinstance(data, str):
            raise serializers.ValidationError("Передайте коэффициент десятичной строкой.")
        return super().to_internal_value(data)


class RuleCreateSerializer(StrictSerializer):
    version = serializers.RegexField(r"^[A-Z0-9][A-Z0-9_.-]*$", max_length=80)
    description = serializers.CharField(
        max_length=2000, allow_blank=True, required=False, default=""
    )
    reason = serializers.CharField(max_length=500)
    overtime_threshold_minutes = MinutesField(min_value=0, max_value=1440, default=120)
    regular_factor = ExactFactorField(default=Decimal("1"))
    overtime_first_factor = ExactFactorField(default=Decimal("1.5"))
    overtime_after_factor = ExactFactorField(default=Decimal("2"))
    weekend_factor = ExactFactorField(default=Decimal("2"))


class RuleApprovalSerializer(StrictSerializer):
    expected_config_hash = serializers.RegexField(r"^[0-9a-f]{64}$")
    reason = serializers.CharField(max_length=500)


class RuleExampleSerializer(serializers.Serializer):
    label = serializers.CharField()
    actual_minutes = serializers.IntegerField()
    weighted_minutes = serializers.CharField()
    weighted_hours = serializers.CharField()
    parts_hours = serializers.ListField(child=serializers.CharField())


class RuleSerializer(serializers.ModelSerializer):
    class Meta:
        model = CalculationRuleVersion
        fields = [
            "id",
            "version",
            "description",
            "engine_version",
            "status",
            "overtime_threshold_minutes",
            "regular_factor",
            "overtime_first_factor",
            "overtime_after_factor",
            "weekend_factor",
            "config_hash",
            "created_by_id",
            "created_at",
            "approved_by_id",
            "approved_at",
        ]
        read_only_fields = fields


class PreviewQuerySerializer(StrictSerializer):
    date_from = serializers.DateField()
    date_to = serializers.DateField()
    employee_id = serializers.IntegerField(min_value=1, required=False)
    rule_version_id = serializers.IntegerField(min_value=1, required=False)
    service_id = serializers.IntegerField(min_value=1, required=False)
    concessionaire_id = serializers.IntegerField(min_value=1, required=False)
    work_type_id = serializers.IntegerField(min_value=1, required=False)

    def validate(self, data):
        if not 0 <= (data["date_to"] - data["date_from"]).days <= 365:
            raise serializers.ValidationError("Допустим диапазон от 1 до 366 дней.")
        return data


class RuleMetadataSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    version = serializers.CharField()
    status = serializers.ChoiceField(choices=CalculationRuleVersion.Status.choices)
    config_hash = serializers.CharField()
    provisional = serializers.BooleanField()


class TotalsSerializer(serializers.Serializer):
    actual_minutes = serializers.IntegerField()
    weighted_minutes = serializers.CharField(
        help_text="Точная десятичная строка, 6 знаков после запятой."
    )


class GroupSerializer(TotalsSerializer):
    service_id = serializers.IntegerField(allow_null=True)
    concessionaire_id = serializers.IntegerField(allow_null=True)
    work_type_id = serializers.IntegerField()
    percent = serializers.CharField(
        help_text="Доля от полного приведённого итога сотрудника за диапазон, до фильтров; 2 знака."
    )


class CalculationLineSerializer(TotalsSerializer):
    entry_id = serializers.IntegerField()
    revision = serializers.IntegerField()
    rate_code = serializers.CharField()
    assignment_id = serializers.IntegerField()
    service_id = serializers.IntegerField(allow_null=True)
    concessionaire_id = serializers.IntegerField(allow_null=True)
    work_type_id = serializers.IntegerField()
    labels = serializers.JSONField()
    work_date = serializers.DateField()
    rule_version_id = serializers.IntegerField()


class CalculatedDaySerializer(serializers.Serializer):
    employee_id = serializers.IntegerField()
    work_date = serializers.DateField()
    revision = serializers.IntegerField()
    rule = RuleMetadataSerializer()
    total_minutes = serializers.IntegerField()
    weighted_minutes = serializers.CharField()
    input_hash = serializers.CharField()
    result_hash = serializers.CharField()


class PeriodRevisionSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    revision = serializers.IntegerField()
    status = serializers.CharField()


class PreviewSerializer(serializers.Serializer):
    employee_id = serializers.IntegerField()
    date_from = serializers.DateField()
    date_to = serializers.DateField()
    preview = serializers.BooleanField()
    provisional = serializers.BooleanField()
    rule_override = serializers.BooleanField()
    rules = RuleMetadataSerializer(many=True)
    periods = PeriodRevisionSerializer(many=True)
    days = CalculatedDaySerializer(many=True)
    totals = TotalsSerializer()
    filtered_totals = TotalsSerializer()
    groups = GroupSerializer(many=True)
    lines = CalculationLineSerializer(many=True)
    input_hash = serializers.CharField()
    result_hash = serializers.CharField()
