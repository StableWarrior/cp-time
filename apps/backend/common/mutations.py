from rest_framework.exceptions import NotFound, ValidationError

from apps.accounts.services import require_admin, security_lock
from apps.audit.services import record
from common.errors import Conflict, PreconditionRequired


def begin_change(actor, reason):
    # Shared with account changes, preventing a concurrent revoked ADMIN from writing.
    security_lock()
    require_admin(actor)
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 500:
        raise ValidationError({"reason": ["Укажите причину (до 500 символов)."]})


def locked(model, pk, expected_revision):
    if expected_revision is None:
        raise PreconditionRequired()
    try:
        obj = model.objects.select_for_update().get(pk=pk)
    except model.DoesNotExist as exc:
        raise NotFound() from exc
    if obj.revision != expected_revision:
        raise Conflict()
    return obj


def snapshot(obj, fields):
    result = {key: getattr(obj, key) for key in ["id", "revision", "is_active", *fields]}
    return {
        key: value.isoformat() if hasattr(value, "isoformat") else value
        for key, value in result.items()
    }


def save_and_audit(obj, *, actor, reason, before, fields, correlation_id=None, action="updated"):
    obj.full_clean()
    if before:
        obj.revision += 1
    obj.save()
    record(
        actor=actor,
        action=f"{obj._meta.model_name}.{action}",
        object_type=obj._meta.label,
        object_id=obj.pk,
        before=before,
        after=snapshot(obj, fields),
        reason=reason,
        correlation_id=correlation_id,
    )
    return obj
