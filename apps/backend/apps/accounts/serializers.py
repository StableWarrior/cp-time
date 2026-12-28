from django.contrib.auth.validators import UnicodeUsernameValidator
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.departments.models import Department
from apps.employees.models import Employee
from common.errors import PreconditionRequired
from common.serializers import StrictSerializer

from .models import User
from .roles import Role


class CSRFSerializer(serializers.Serializer):
    csrf_token = serializers.CharField()


class LoginSerializer(StrictSerializer):
    username = serializers.CharField(max_length=150)
    password = serializers.CharField(max_length=1024, trim_whitespace=False, write_only=True)

    def validate_username(self, value):
        return User.normalize_username(value)


class UserSerializer(serializers.ModelSerializer):
    roles = serializers.SerializerMethodField()
    employee_id = serializers.SerializerMethodField()
    can_reopen_period = serializers.SerializerMethodField()
    revision = serializers.IntegerField(source="session_version", read_only=True)

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "email",
            "first_name",
            "last_name",
            "is_active",
            "roles",
            "employee_id",
            "revision",
            "can_reopen_period",
        ]
        read_only_fields = fields

    @extend_schema_field(serializers.ListField(child=serializers.ChoiceField(choices=Role.values)))
    def get_roles(self, obj):
        return sorted(obj.groups.filter(name__in=Role.values).values_list("name", flat=True))

    @extend_schema_field(serializers.IntegerField(allow_null=True))
    def get_employee_id(self, obj):
        try:
            return obj.employee.pk
        except Employee.DoesNotExist:
            return None

    @extend_schema_field(serializers.BooleanField())
    def get_can_reopen_period(self, obj):
        from apps.timesheets.permissions import can_reopen

        return can_reopen(obj)


class LoginResponseSerializer(serializers.Serializer):
    user = UserSerializer()
    csrf_token = serializers.CharField()


class CreateAccountSerializer(StrictSerializer):
    username = serializers.CharField(max_length=150, validators=[UnicodeUsernameValidator()])
    email = serializers.EmailField()
    password = serializers.CharField(max_length=1024, trim_whitespace=False, write_only=True)
    roles = serializers.ListField(
        child=serializers.ChoiceField(choices=Role.values), allow_empty=False
    )
    reason = serializers.CharField(max_length=500)

    def validate_username(self, value):
        return User.normalize_username(value)


class RevisionSerializer(StrictSerializer):
    expected_revision = serializers.IntegerField(min_value=1)
    reason = serializers.CharField(max_length=500)

    def to_internal_value(self, data):
        if isinstance(data, dict) and "expected_revision" not in data:
            raise PreconditionRequired()
        return super().to_internal_value(data)


class ChangeRolesSerializer(RevisionSerializer):
    roles = serializers.ListField(
        child=serializers.ChoiceField(choices=Role.values), allow_empty=False
    )


class ChangeActiveSerializer(RevisionSerializer):
    is_active = serializers.BooleanField()


class ChangeReopenPermissionSerializer(RevisionSerializer):
    allowed = serializers.BooleanField()


class ChangePasswordSerializer(RevisionSerializer):
    password = serializers.CharField(max_length=1024, trim_whitespace=False, write_only=True)


class ChangeProfileSerializer(RevisionSerializer):
    username = serializers.CharField(
        max_length=150, validators=[UnicodeUsernameValidator()], required=False
    )
    email = serializers.EmailField(required=False)
    password = serializers.CharField(
        max_length=1024, trim_whitespace=False, write_only=True, required=False
    )

    def validate_username(self, value):
        return User.normalize_username(value)

    def validate(self, attrs):
        if not {"username", "email", "password"} & set(attrs):
            raise serializers.ValidationError("Укажите, что изменить: логин, email или пароль.")
        return attrs


class ScopeInputSerializer(StrictSerializer):
    department_id = serializers.PrimaryKeyRelatedField(
        queryset=Department.objects.filter(is_active=True)
    )
    include_descendants = serializers.BooleanField(default=False)


class ChangeScopesSerializer(RevisionSerializer):
    scopes = ScopeInputSerializer(many=True, allow_empty=True)

    def validate_scopes(self, scopes):
        ids = [item["department_id"].pk for item in scopes]
        if len(ids) != len(set(ids)):
            raise serializers.ValidationError("Подразделения не должны повторяться.")
        return scopes


class ScopeReadSerializer(serializers.Serializer):
    department_id = serializers.IntegerField()
    department_name = serializers.CharField(source="department.name")
    include_descendants = serializers.BooleanField()


class AccountAccessSerializer(serializers.Serializer):
    user = UserSerializer()
    scopes = ScopeReadSerializer(many=True)
