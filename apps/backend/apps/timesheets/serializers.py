from rest_framework import serializers

from apps.accounts.serializers import RevisionSerializer
from apps.approvals.models import TimesheetApproval
from apps.calculations.models import CalculationSnapshot
from apps.calculations.serializers import RuleSerializer
from common.serializers import StrictSerializer

from .models import ReportingPeriod, Timesheet


class PeriodSerializer(serializers.ModelSerializer):
    end_date = serializers.DateField(read_only=True)

    class Meta:
        model = ReportingPeriod
        fields = [
            "id",
            "month",
            "end_date",
            "status",
            "revision",
            "calculation_rule_id",
            "active_closure_id",
            "closed_at",
            "closed_by_id",
        ]
        read_only_fields = fields


class PeriodCreateSerializer(StrictSerializer):
    month = serializers.DateField()
    reason = serializers.CharField(max_length=500)
    calculation_rule_id = serializers.IntegerField(min_value=1, required=False)

    def validate_month(self, value):
        if value.day != 1:
            raise serializers.ValidationError("Укажите первое число месяца.")
        return value


class PeriodReadinessSerializer(serializers.Serializer):
    period = PeriodSerializer()
    rule = RuleSerializer()
    expected_count = serializers.IntegerField()
    prepared_count = serializers.IntegerField()
    missing_count = serializers.IntegerField()
    unexpected_count = serializers.IntegerField()
    counts = serializers.DictField(child=serializers.IntegerField())
    blockers = serializers.ListField(child=serializers.CharField())


class ApproverOptionSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()


class TimesheetSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source="employee.person.full_name", read_only=True)
    personnel_number = serializers.CharField(source="employee.personnel_number", read_only=True)
    month = serializers.DateField(source="period.month", read_only=True)

    class Meta:
        model = Timesheet
        fields = [
            "id",
            "employee_id",
            "period_id",
            "employee_name",
            "personnel_number",
            "month",
            "status",
            "revision",
            "approver_id",
            "submitted_by_id",
            "submitted_at",
            "approved_by_id",
            "approved_at",
            "return_reason",
        ]
        read_only_fields = fields


class AssignApproverSerializer(RevisionSerializer):
    approver_id = serializers.IntegerField(min_value=1)


class AssignAndSubmitSerializer(RevisionSerializer):
    approver_id = serializers.IntegerField(min_value=1)
    reason = serializers.CharField(max_length=500, default="Назначение и отправка на согласование")


class TransitionSerializer(RevisionSerializer):
    reason = serializers.CharField(max_length=500, required=False, default="Переход табеля")


class BulkApprovalItemSerializer(StrictSerializer):
    id = serializers.IntegerField(min_value=1)
    expected_revision = serializers.IntegerField(min_value=1)


class BulkApprovalSerializer(StrictSerializer):
    items = BulkApprovalItemSerializer(many=True, min_length=1, max_length=100)
    reason = serializers.CharField(max_length=500)


class DecisionSerializer(serializers.ModelSerializer):
    class Meta:
        model = TimesheetApproval
        fields = [
            "id",
            "timesheet_id",
            "timesheet_revision",
            "input_revision",
            "decision",
            "before_status",
            "after_status",
            "actor_id",
            "reason",
            "payload",
            "created_at",
        ]
        read_only_fields = fields


class SnapshotSerializer(serializers.ModelSerializer):
    superseded = serializers.BooleanField(read_only=True)

    class Meta:
        model = CalculationSnapshot
        fields = [
            "id",
            "closure_id",
            "timesheet_id",
            "timesheet_revision",
            "rule_version_id",
            "input_hash",
            "result_hash",
            "payload",
            "created_at",
            "superseded",
        ]
        read_only_fields = fields


class BulkApproverAssignSerializer(StrictSerializer):
    department_id = serializers.IntegerField(min_value=1)
    month = serializers.DateField()
    approver_id = serializers.IntegerField(min_value=1)
    reason = serializers.CharField(max_length=500, default="Массовое назначение согласующего")
