from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.accounts.serializers import CreateAccountSerializer, RevisionSerializer
from common.serializers import StrictSerializer

from .models import Employee, EmployeeAssignmentHistory


class AssignmentSerializer(serializers.Serializer):
    department_id = serializers.IntegerField()
    department_name = serializers.CharField()
    position_id = serializers.IntegerField()
    position_name = serializers.CharField()
    schedule_id = serializers.IntegerField(allow_null=True)


class EmployeeSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(source="person.full_name", read_only=True)
    assignment = serializers.SerializerMethodField()

    class Meta:
        model = Employee
        fields = [
            "id",
            "person_id",
            "user_id",
            "personnel_number",
            "full_name",
            "is_active",
            "start_date",
            "end_date",
            "assignment",
            "notes",
            "revision",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    @extend_schema_field(AssignmentSerializer(allow_null=True))
    def get_assignment(self, obj):
        if not obj.effective_assignments:
            return None
        assignment = obj.effective_assignments[0]
        return {
            "department_id": assignment.department_id,
            "department_name": assignment.department_name_snapshot or assignment.department.name,
            "position_id": assignment.position_id,
            "position_name": assignment.position_name_snapshot or assignment.position.name,
            "schedule_id": assignment.schedule_id,
        }


class AssignmentHistorySerializer(serializers.ModelSerializer):
    class Meta:
        model = EmployeeAssignmentHistory
        fields = [
            "id",
            "department_id",
            "position_id",
            "schedule_id",
            "valid_from",
            "valid_to",
            "department_name_snapshot",
            "position_name_snapshot",
        ]
        read_only_fields = fields


class EmployeeCreateSerializer(StrictSerializer):
    person_id = serializers.IntegerField(min_value=1)
    user_id = serializers.IntegerField(min_value=1, allow_null=True, required=False)
    personnel_number = serializers.CharField(max_length=40)
    start_date = serializers.DateField()
    end_date = serializers.DateField(allow_null=True, required=False)
    notes = serializers.CharField(max_length=2000, allow_blank=True, required=False)
    department_id = serializers.IntegerField(min_value=1)
    position_id = serializers.IntegerField(min_value=1)
    schedule_id = serializers.IntegerField(min_value=1, allow_null=True, required=False)
    reason = serializers.CharField(max_length=500)


class EmployeeUpdateSerializer(RevisionSerializer):
    personnel_number = serializers.CharField(max_length=40, required=False)
    end_date = serializers.DateField(allow_null=True, required=False)
    notes = serializers.CharField(max_length=2000, allow_blank=True, required=False)


class TransferSerializer(RevisionSerializer):
    effective_from = serializers.DateField()
    department_id = serializers.IntegerField(min_value=1)
    position_id = serializers.IntegerField(min_value=1)
    schedule_id = serializers.IntegerField(min_value=1, allow_null=True, required=False)


class LinkUserSerializer(RevisionSerializer):
    user_id = serializers.IntegerField(min_value=1, allow_null=True)


class OnboardingPersonSerializer(StrictSerializer):
    first_name = serializers.CharField(max_length=100)
    last_name = serializers.CharField(max_length=100)
    middle_name = serializers.CharField(max_length=100, allow_blank=True, default="")


class OnboardingAccountSerializer(CreateAccountSerializer):
    def get_fields(self):
        fields = super().get_fields()
        fields.pop("reason")
        fields.pop("roles")
        return fields


class EmployeeOnboardSerializer(EmployeeCreateSerializer):
    person_id = serializers.IntegerField(min_value=1, required=False)
    person = OnboardingPersonSerializer(required=False)
    account = OnboardingAccountSerializer(required=False)

    def validate(self, data):
        if ("person" in data) == ("person_id" in data):
            raise serializers.ValidationError("Укажите новое физлицо или выберите существующее.")
        if "account" in data and data.get("user_id") is not None:
            raise serializers.ValidationError("Выберите создание учётки или существующую учётку.")
        return data
