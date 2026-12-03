from rest_framework import serializers

from apps.accounts.serializers import RevisionSerializer
from common.serializers import StrictSerializer

from .models import TimeEntry, TimeEntryPolicy


class MinutesField(serializers.IntegerField):
    def to_internal_value(self, data):
        if type(data) is not int:
            raise serializers.ValidationError("Укажите целое число минут.")
        return super().to_internal_value(data)


class EntryDataSerializer(StrictSerializer):
    work_date = serializers.DateField()
    service_id = serializers.IntegerField(min_value=1, allow_null=True)
    concessionaire_id = serializers.IntegerField(min_value=1, allow_null=True)
    work_type_id = serializers.IntegerField(min_value=1)
    rate_type_id = serializers.IntegerField(min_value=1)
    duration_minutes = MinutesField(min_value=1, max_value=1440)
    comment = serializers.CharField(max_length=2000, allow_blank=True, required=False, default="")


class EntryCreateSerializer(EntryDataSerializer):
    reason = serializers.CharField(max_length=500, required=False, default="")


class EntryDeleteSerializer(RevisionSerializer):
    reason = serializers.CharField(max_length=500, required=False, default="")


class EntryUpdateSerializer(EntryDeleteSerializer, EntryDataSerializer):
    def get_fields(self):
        fields = super().get_fields()
        for name, field in fields.items():
            if name not in {"expected_revision", "reason"}:
                field.required = False
                field.default = serializers.empty
        return fields


class BulkUpdateSerializer(EntryUpdateSerializer):
    id = serializers.IntegerField(min_value=1)

    def get_fields(self):
        fields = super().get_fields()
        fields.pop("reason", None)
        fields["id"].required = True
        return fields


class BulkDeleteSerializer(EntryDeleteSerializer):
    id = serializers.IntegerField(min_value=1)

    def get_fields(self):
        fields = super().get_fields()
        fields.pop("reason", None)
        return fields


class BulkSerializer(StrictSerializer):
    create = EntryDataSerializer(many=True, required=False, default=list, max_length=100)
    update = BulkUpdateSerializer(many=True, required=False, default=list, max_length=100)
    delete = BulkDeleteSerializer(many=True, required=False, default=list, max_length=100)
    reason = serializers.CharField(max_length=500, required=False, default="")

    def validate(self, data):
        count = sum(len(data[key]) for key in ["create", "update", "delete"])
        if not 1 <= count <= 100:
            raise serializers.ValidationError("Пакет должен содержать от 1 до 100 операций.")
        ids = [item["id"] for item in [*data["update"], *data["delete"]]]
        if len(ids) != len(set(ids)):
            raise serializers.ValidationError("ID записи не должен повторяться в пакете.")
        return data


class CopyDaySerializer(StrictSerializer):
    source_date = serializers.DateField()
    target_date = serializers.DateField()
    expected_source_revision = serializers.IntegerField(min_value=1)
    reason = serializers.CharField(max_length=500, required=False, default="")

    def validate(self, data):
        if data["source_date"] == data["target_date"]:
            raise serializers.ValidationError("Для копирования выберите другой день.")
        return data


class EntrySerializer(serializers.ModelSerializer):
    employee_id = serializers.IntegerField(source="day.employee_id", read_only=True)
    work_date = serializers.DateField(source="day.work_date", read_only=True)

    class Meta:
        model = TimeEntry
        fields = [
            "id",
            "employee_id",
            "work_date",
            "timesheet_id",
            "assignment_id",
            "service_id",
            "concessionaire_id",
            "work_type_id",
            "rate_type_id",
            "duration_minutes",
            "comment",
            "source",
            "revision",
            "labels",
            "is_deleted",
            "created_by_id",
            "updated_by_id",
            "created_at",
            "updated_at",
            "deleted_at",
        ]
        read_only_fields = fields


class DaySerializer(serializers.Serializer):
    employee_id = serializers.IntegerField()
    work_date = serializers.DateField()
    revision = serializers.IntegerField()
    total_minutes = serializers.IntegerField()
    norm_minutes = serializers.IntegerField(allow_null=True)
    warnings = serializers.ListField(child=serializers.CharField())
    weighted_minutes = serializers.CharField()
    calculation_rule_id = serializers.IntegerField()
    calculation_rule_version = serializers.CharField()
    calculation_rule_status = serializers.CharField()
    provisional = serializers.BooleanField()
    input_hash = serializers.CharField()
    result_hash = serializers.CharField()


class MutationResultSerializer(serializers.Serializer):
    entries = EntrySerializer(many=True)
    deleted_ids = serializers.ListField(child=serializers.IntegerField())
    days = DaySerializer(many=True)


class PolicySerializer(serializers.ModelSerializer):
    class Meta:
        model = TimeEntryPolicy
        fields = ["allow_unallocated_service", "allow_unallocated_concessionaire", "revision"]
        read_only_fields = fields


class PolicyUpdateSerializer(RevisionSerializer):
    allow_unallocated_service = serializers.BooleanField(required=False)
    allow_unallocated_concessionaire = serializers.BooleanField(required=False)
