from rest_framework import serializers

from apps.accounts.serializers import RevisionSerializer
from apps.departments.models import Department
from apps.employees.models import NaturalPerson, WorkSchedule
from common.serializers import StrictSerializer

from .models import Concessionaire, Position, RateType, Service, WorkType
from .services import FIELDS


class PatchFieldsMixin:
    def get_fields(self):
        fields = super().get_fields()
        fields.pop("code", None)
        for name, field in fields.items():
            if name not in {"reason", "expected_revision"}:
                field.required = False
                field.default = serializers.empty
        return fields


class CatalogCreateSerializer(StrictSerializer):
    code = serializers.CharField(max_length=40, required=False)
    name = serializers.CharField(max_length=250)
    description = serializers.CharField(max_length=2000, allow_blank=True, required=False)
    reason = serializers.CharField(max_length=500)


class ExternalCreateSerializer(CatalogCreateSerializer):
    external_id = serializers.CharField(max_length=100, allow_blank=True, required=False)


class ServiceCreateSerializer(ExternalCreateSerializer):
    short_name = serializers.CharField(max_length=100, allow_blank=True, required=False)


class RateTypeCreateSerializer(CatalogCreateSerializer):
    code = serializers.ChoiceField(choices=RateType.Code.choices)


class WorkScheduleCreateSerializer(CatalogCreateSerializer):
    timezone = serializers.CharField(max_length=64, required=False)
    daily_norm_minutes = serializers.IntegerField(min_value=1, max_value=1440, required=False)


class DepartmentCreateSerializer(StrictSerializer):
    code = serializers.CharField(max_length=40)
    name = serializers.CharField(max_length=250)
    parent_id = serializers.IntegerField(min_value=1, allow_null=True, required=False)
    reason = serializers.CharField(max_length=500)


class PersonCreateSerializer(StrictSerializer):
    first_name = serializers.CharField(max_length=100)
    last_name = serializers.CharField(max_length=100)
    middle_name = serializers.CharField(max_length=100, allow_blank=True, required=False)
    reason = serializers.CharField(max_length=500)


INPUTS = {
    Position: CatalogCreateSerializer,
    Service: ServiceCreateSerializer,
    Concessionaire: ExternalCreateSerializer,
    WorkType: CatalogCreateSerializer,
    RateType: RateTypeCreateSerializer,
    WorkSchedule: WorkScheduleCreateSerializer,
    Department: DepartmentCreateSerializer,
    NaturalPerson: PersonCreateSerializer,
}


def serializers_for(model):
    """Give each concrete resource stable, distinct OpenAPI component names."""
    name = model.__name__
    fields = ["id", *FIELDS[model], "is_active", "revision", "created_at", "updated_at"]
    meta = type("Meta", (), {"model": model, "fields": fields, "read_only_fields": fields})
    output = type(f"{name}Serializer", (serializers.ModelSerializer,), {"Meta": meta})
    create = type(f"{name}CreateSerializer", (INPUTS[model],), {})
    update = type(f"{name}UpdateSerializer", (PatchFieldsMixin, RevisionSerializer, create), {})
    return output, create, update
