from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import Group, Permission
from django.contrib.auth.password_validation import validate_password
from django.db import connection, transaction
from django.db.models import Q
from django.middleware.csrf import get_token, rotate_token
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.audit.services import record
from apps.departments.models import ManagerScope
from common.dates import business_today
from common.errors import Conflict

from .models import User
from .roles import Role, roles_for
from .signals import revoke_user_sessions
from .throttling import client_ip, reserve_attempt


def sign_in(request, *, username, password):
    reserve_attempt(username, client_ip(request))
    user = authenticate(request=request, username=username, password=password)
    if user is None:
        raise PermissionDenied("Неверный логин или пароль.", code="invalid_credentials")
    login(request, user)
    return user, get_token(request)


def sign_out(request):
    logout(request)
    rotate_token(request)


def security_lock():
    # Serialize infrequent account/role changes, including the last active ADMIN check.
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(hashtext('cp-time:account-security'))")


def require_admin(actor):
    current = User.objects.get(pk=actor.pk)
    if Role.ADMIN not in roles_for(current):
        raise PermissionDenied("Требуется роль администратора.")


def snapshot(user):
    from apps.timesheets.permissions import can_reopen

    return {
        "can_reopen_period": can_reopen(user),
        "username": user.username,
        "email": user.email,
        "is_active": user.is_active,
        "roles": sorted(user.groups.filter(name__in=Role.values).values_list("name", flat=True)),
        "revision": user.session_version,
    }


def role_groups(roles):
    names = set(roles)
    if not names or not names <= set(Role.values):
        raise ValidationError({"roles": ["Выберите допустимые роли."]})
    groups = list(Group.objects.filter(name__in=names))
    if len(groups) != len(names):
        raise Conflict("Системные роли не настроены. Проверьте миграции.", code="roles_unavailable")
    return groups


@transaction.atomic
def create_account(
    *, actor, username, email, password, roles, reason, correlation_id=None, bootstrap=False
):
    security_lock()
    if bootstrap:
        if (
            actor is not None
            or set(roles) != {Role.ADMIN}
            or User.objects.filter(is_active=True, groups__name=Role.ADMIN).exists()
        ):
            raise ValidationError("Первый администратор уже создан.")
    else:
        require_admin(actor)
    if User.objects.filter(username=username).exists():
        raise ValidationError({"username": ["Этот логин уже используется."]})
    user = User(username=username, email=email)
    user.full_clean(exclude=["password"])
    validate_password(password, user)
    user.set_password(password)
    user.save()
    user.groups.set(role_groups(roles))
    record(
        actor=actor,
        action="account.created",
        object_id=user.pk,
        before={},
        after=snapshot(user),
        reason=reason,
        correlation_id=correlation_id,
    )
    return user


def locked_account(actor, account_id, expected_revision):
    security_lock()
    require_admin(actor)
    try:
        user = User.objects.select_for_update().get(pk=account_id)
    except User.DoesNotExist as exc:
        raise NotFound() from exc
    if user.session_version != expected_revision:
        raise Conflict()
    return user


def protect_last_admin(user, *, roles=None, is_active=None):
    current = roles_for(user)
    remains_admin = (user.is_active if is_active is None else is_active) and Role.ADMIN in (
        current if roles is None else roles
    )
    if (
        Role.ADMIN in current
        and not remains_admin
        and not User.objects.filter(is_active=True, groups__name=Role.ADMIN)
        .exclude(pk=user.pk)
        .exists()
    ):
        raise Conflict("Нельзя отключить последнего активного администратора.", code="last_admin")


@transaction.atomic
def change_account(
    *, actor, account_id, expected_revision, reason, kind, value, correlation_id=None
):
    user = locked_account(actor, account_id, expected_revision)
    before = snapshot(user)
    if kind == "roles":
        protect_last_admin(user, roles=set(value))
        user.groups.set(role_groups(value))
    elif kind == "active":
        protect_last_admin(user, is_active=value)
        user.is_active = value
        user.save(update_fields=["is_active", "updated_at"])
    elif kind == "password":
        validate_password(value, user)
        user.set_password(value)
        user.save(update_fields=["password", "updated_at"])
    elif kind == "reopen_permission":
        if value and not roles_for(user) & {Role.ADMIN, Role.ACCOUNTANT}:
            raise ValidationError(
                {"allowed": ["Полномочие назначается активному ADMIN или ACCOUNTANT."]}
            )
        permission = Permission.objects.get(
            content_type__app_label="timesheets",
            content_type__model="reportingperiod",
            codename="reopen_period",
        )
        if value:
            user.user_permissions.add(permission)
        else:
            user.user_permissions.remove(permission)
    else:
        raise ValueError("Unsupported account mutation")
    user.refresh_from_db()
    record(
        actor=actor,
        action=f"account.{kind}_changed",
        object_id=user.pk,
        before=before,
        after=snapshot(user),
        reason=reason,
        correlation_id=correlation_id,
    )
    return user


@transaction.atomic
def change_profile(
    *,
    actor,
    account_id,
    expected_revision,
    reason,
    username=None,
    email=None,
    password=None,
    correlation_id=None,
):
    """Логин, email и пароль меняются одной операцией: все изменения или ни одного."""
    user = locked_account(actor, account_id, expected_revision)
    before = snapshot(user)
    fields = []
    if username is not None and username != user.username:
        if User.objects.filter(username=username).exclude(pk=user.pk).exists():
            raise ValidationError({"username": ["Этот логин уже используется."]})
        user.username = username
        fields.append("username")
    if email is not None and email != user.email:
        user.email = email
        fields.append("email")
    if fields:
        user.full_clean(exclude=["password"])
    if password is not None:
        validate_password(password, user)
        user.set_password(password)
        fields.append("password")
    if not fields:
        raise ValidationError("Ничего не изменено.")
    user.save(update_fields=[*fields, "updated_at"])
    user.refresh_from_db()
    after = snapshot(user)
    if password is not None:
        after["password_changed"] = True
    record(
        actor=actor,
        action="account.profile_changed",
        object_id=user.pk,
        before=before,
        after=after,
        reason=reason,
        correlation_id=correlation_id,
    )
    return user


@transaction.atomic
def change_scopes(*, actor, account_id, expected_revision, reason, scopes, correlation_id=None):
    user = locked_account(actor, account_id, expected_revision)
    for scope in scopes:
        scope["department_id"].refresh_from_db()
        if not scope["department_id"].is_active:
            raise ValidationError({"scopes": ["Подразделение уже архивировано."]})
    if not roles_for(user) & {Role.MANAGER, Role.ADMIN}:
        raise ValidationError({"scopes": ["Область назначается руководителю или администратору."]})
    before = snapshot(user)
    before["scopes"] = list(
        user.manager_scopes.values("department_id", "include_descendants", "valid_from", "valid_to")
    )
    # Audit stores dates as ISO strings; its payload never includes passwords or session hashes.
    before["scopes"] = [
        {k: v.isoformat() if hasattr(v, "isoformat") else v for k, v in item.items()}
        for item in before["scopes"]
    ]
    today = business_today()
    # Preserve past grants; today's replacement is represented by the immutable audit event.
    user.manager_scopes.filter(valid_from__gte=today).delete()
    user.manager_scopes.filter(valid_from__lt=today).filter(
        Q(valid_to__isnull=True) | Q(valid_to__gt=today)
    ).update(valid_to=today)
    ManagerScope.objects.bulk_create(
        [
            ManagerScope(
                manager=user,
                department=item["department_id"],
                include_descendants=item["include_descendants"],
                valid_from=today,
            )
            for item in scopes
        ]
    )
    revoke_user_sessions([user.pk])
    User.objects.filter(pk=user.pk).update(updated_at=timezone.now())
    user.refresh_from_db()
    after = snapshot(user)
    after["scopes"] = [
        {
            "department_id": item["department_id"].pk,
            "include_descendants": item["include_descendants"],
        }
        for item in scopes
    ]
    record(
        actor=actor,
        action="account.scopes_changed",
        object_id=user.pk,
        before=before,
        after=after,
        reason=reason,
        correlation_id=correlation_id,
    )
    return user
