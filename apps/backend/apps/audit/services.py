from uuid import uuid4

from .models import AuditLog


def record(
    *,
    actor,
    action,
    object_id,
    before,
    after,
    reason,
    correlation_id=None,
    object_type="accounts.User",
):
    # Callers supply explicit snapshots; never pass request.data or model.__dict__.
    return AuditLog.objects.create(
        actor=actor,
        action=action,
        object_type=object_type,
        object_id=str(object_id),
        before=before,
        after=after,
        reason=reason,
        correlation_id=correlation_id or uuid4(),
    )
