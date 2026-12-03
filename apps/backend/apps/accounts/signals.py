from django.contrib.auth.models import Group
from django.db.models import F
from django.db.models.signals import m2m_changed, pre_delete
from django.dispatch import receiver
from django.utils import timezone

from .models import User


def revoke_user_sessions(user_ids):
    User.objects.filter(pk__in=user_ids).update(
        session_version=F("session_version") + 1, updated_at=timezone.now()
    )


@receiver(m2m_changed, sender=User.groups.through)
@receiver(m2m_changed, sender=User.user_permissions.through)
def membership_changed(sender, instance, action, reverse, pk_set, **kwargs):
    if action == "pre_clear":
        instance._session_users = (
            list(instance.user_set.values_list("pk", flat=True)) if reverse else [instance.pk]
        )
    if action not in {"post_add", "post_remove", "post_clear"}:
        return
    ids = (
        getattr(instance, "_session_users", [])
        if action == "post_clear"
        else (pk_set if reverse else [instance.pk])
    )
    revoke_user_sessions(ids)
    if not reverse:
        instance.refresh_from_db(fields=["session_version"])


@receiver(m2m_changed, sender=Group.permissions.through)
def group_permissions_changed(sender, instance, action, reverse, pk_set, **kwargs):
    if action == "pre_clear":
        groups = instance.group_set.all() if reverse else Group.objects.filter(pk=instance.pk)
        instance._session_users = list(
            User.objects.filter(groups__in=groups).values_list("pk", flat=True)
        )
    if action not in {"post_add", "post_remove", "post_clear"}:
        return
    if action == "post_clear":
        ids = getattr(instance, "_session_users", [])
    else:
        groups = (
            Group.objects.filter(pk__in=pk_set) if reverse else Group.objects.filter(pk=instance.pk)
        )
        ids = User.objects.filter(groups__in=groups).values_list("pk", flat=True)
    revoke_user_sessions(ids)


@receiver(pre_delete, sender=Group)
def group_deleted(sender, instance, **kwargs):
    revoke_user_sessions(instance.user_set.values_list("pk", flat=True))
