from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.db import transaction
from django.db.models import Max, Q
from rest_framework.exceptions import ValidationError

from apps.departments.models import Department, ManagerScope
from apps.employees.models import EmployeeAssignmentHistory, NaturalPerson, WorkSchedule
from common.dates import business_today
from common.errors import Conflict
from common.mutations import begin_change, locked, save_and_audit, snapshot

from .models import Concessionaire, Position, RateType, Service, WorkType

FIELDS = {
    Position: ["code", "name", "description"],
    Service: ["code", "name", "description", "short_name", "external_id"],
    Concessionaire: ["code", "name", "description", "external_id"],
    WorkType: ["code", "name", "description"],
    RateType: ["code", "name", "description"],
    WorkSchedule: ["code", "name", "description", "timezone", "daily_norm_minutes"],
    Department: ["code", "name", "parent_id"],
    NaturalPerson: ["last_name", "first_name", "middle_name"],
}


def validate_catalog(obj):
    if isinstance(obj, WorkSchedule):
        try:
            ZoneInfo(obj.timezone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValidationError({"timezone": ["Неизвестный часовой пояс IANA."]}) from exc
    if isinstance(obj, Department) and obj.parent_id:
        seen = {obj.pk} if obj.pk else set()
        parent_id = obj.parent_id
        while parent_id:
            if parent_id in seen:
                raise ValidationError({"parent_id": ["Цикл подчинённости запрещён."]})
            seen.add(parent_id)
            parent = Department.objects.filter(pk=parent_id).first()
            if parent is None or not parent.is_active:
                raise ValidationError({"parent_id": ["Выберите активное подразделение."]})
            parent_id = parent.parent_id


def validate_archive(obj):
    if isinstance(obj, NaturalPerson) and obj.employee_set.filter(is_active=True).exists():
        raise Conflict("Сначала архивируйте связанные трудоустройства.", code="in_use")
    if isinstance(obj, Department):
        today = business_today()
        future_or_current = Q(valid_to__isnull=True) | Q(valid_to__gt=today)
        if (
            Department.objects.filter(parent=obj, is_active=True).exists()
            or EmployeeAssignmentHistory.objects.filter(department=obj, employee__is_active=True)
            .filter(future_or_current)
            .exists()
            or ManagerScope.objects.filter(department=obj).filter(future_or_current).exists()
        ):
            raise Conflict(
                "Сначала перенесите сотрудников, дочерние отделы и области руководителей.",
                code="in_use",
            )


@transaction.atomic
def change_catalog(
    *,
    actor,
    model,
    values,
    reason,
    pk=None,
    expected_revision=None,
    action="updated",
    correlation_id=None,
):
    begin_change(actor, reason)
    fields = FIELDS[model]
    allowed = set(fields) if pk is None else set(fields) - {"code"}
    if set(values) - allowed:
        raise ValidationError("Недопустимые поля изменения.")
    obj = model() if pk is None else locked(model, pk, expected_revision)
    before = {} if pk is None else snapshot(obj, fields)

    # Автогенерация code из id при создании новой записи
    if pk is None and "code" not in values and "code" in fields:
        obj.save()
        obj.code = str(obj.id)
        obj.save(update_fields=["code"])

    if action in {"archived", "restored"}:
        desired = action == "restored"
        if obj.is_active == desired:
            raise Conflict("Запись уже находится в этом состоянии.", code="invalid_state")
        if desired:
            validate_catalog(obj)
        else:
            validate_archive(obj)
        obj.is_active = desired
    else:
        if not obj.is_active:
            raise Conflict("Сначала восстановите запись из архива.", code="archived")
        if pk is not None and not values:
            raise ValidationError("Укажите изменяемые поля.")
        for key, value in values.items():
            setattr(obj, key, value)
        validate_catalog(obj)
    return save_and_audit(
        obj,
        actor=actor,
        reason=reason,
        before=before,
        fields=fields,
        correlation_id=correlation_id,
        action="created" if pk is None else action,
    )
