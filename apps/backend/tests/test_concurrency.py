from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.db import close_old_connections, connections
from rest_framework.exceptions import Throttled

from apps.accounts.throttling import reserve_attempt


@pytest.mark.django_db(transaction=True)
def test_concurrent_login_budget_uses_database_locks(settings):
    settings.AUTH_LOGIN_ACCOUNT_LIMIT = 3
    settings.AUTH_LOGIN_IP_LIMIT = 50
    barrier = Barrier(8)

    def attempt(index):
        close_old_connections()
        try:
            barrier.wait(timeout=10)
            reserve_attempt("same-account", f"192.0.2.{index + 1}")
            return True
        except Throttled:
            return False
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(attempt, range(8)))
    assert sum(results) == 3


@pytest.mark.django_db(transaction=True)
def test_concurrent_admin_demotions_preserve_last_admin(user_factory):
    from django.contrib.auth.models import Group

    from apps.accounts.models import User
    from apps.accounts.roles import Role
    from apps.accounts.services import change_account
    from apps.audit.models import AuditLog
    from common.errors import Conflict

    admins = [user_factory(f"admin-{index}", Role.ADMIN) for index in range(2)]
    # Transaction tests flush migration seed data after each case.
    Group.objects.get_or_create(name=Role.EMPLOYEE)
    barrier = Barrier(2)

    def demote(user):
        close_old_connections()
        try:
            barrier.wait(timeout=10)
            change_account(
                actor=user,
                account_id=user.pk,
                expected_revision=user.session_version,
                reason="Передача полномочий",
                kind="roles",
                value=[Role.EMPLOYEE],
            )
            return "changed"
        except Conflict as exc:
            return exc.detail.code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(demote, admins))
    assert sorted(results) == ["changed", "last_admin"]
    assert User.objects.filter(is_active=True, groups__name=Role.ADMIN).count() == 1
    assert AuditLog.objects.filter(action="account.roles_changed").count() == 1


@pytest.mark.django_db(transaction=True)
def test_concurrent_catalog_updates_do_not_lose_revision(user_factory):
    from apps.accounts.roles import Role
    from apps.audit.models import AuditLog
    from apps.directories.models import Position
    from apps.directories.services import change_catalog
    from common.errors import Conflict

    admin = user_factory("catalog-admin", Role.ADMIN)
    position = Position.objects.create(code="p", name="Исходное")
    barrier = Barrier(2)

    def update(index):
        close_old_connections()
        try:
            barrier.wait(timeout=10)
            change_catalog(
                actor=admin,
                model=Position,
                pk=position.pk,
                expected_revision=position.revision,
                values={"name": f"Имя {index}"},
                reason="Уточнение",
            )
            return "updated"
        except Conflict:
            return "conflict"
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(update, range(2)))
    assert sorted(results) == ["conflict", "updated"]
    position.refresh_from_db()
    assert position.revision == 2
    assert AuditLog.objects.filter(object_type="directories.Position").count() == 1
