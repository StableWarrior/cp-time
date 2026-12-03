import json
from io import StringIO
from unittest.mock import patch

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, transaction

from apps.accounts.models import User
from apps.accounts.roles import Role
from apps.audit.models import AuditLog
from tests.conftest import TEST_PASSWORD

pytestmark = pytest.mark.django_db


def test_admin_creation_is_audited_and_cannot_set_django_privileges(
    api_client, admin_user, sign_in
):
    sign_in(api_client, admin_user)
    payload = {
        "username": "new-user",
        "email": "new@example.test",
        "password": TEST_PASSWORD,
        "roles": [Role.EMPLOYEE],
        "reason": "Приём сотрудника",
    }
    denied = api_client.post("/api/v1/users/", {**payload, "is_superuser": True}, format="json")
    assert denied.status_code == 400
    result = api_client.post("/api/v1/users/", payload, format="json")
    assert result.status_code == 201, result.content
    user = User.objects.get(username="new-user")
    assert user.check_password(TEST_PASSWORD) and not user.is_superuser and not user.is_staff
    audit = AuditLog.objects.get(action="account.created")
    assert audit.actor_id == admin_user.pk
    assert str(audit.correlation_id) == result["X-Correlation-ID"]
    assert TEST_PASSWORD not in json.dumps(audit.after)
    assert "password" not in audit.after


@pytest.mark.parametrize("role", [Role.EMPLOYEE, Role.MANAGER, Role.ACCOUNTANT])
def test_only_admin_can_manage_users_and_read_audit(api_client, user_factory, sign_in, role):
    user = user_factory("not-admin", role)
    sign_in(api_client, user)
    for path in ["/api/v1/users/", "/api/v1/audit/"]:
        assert api_client.get(path).status_code == 403
    assert (
        api_client.post(
            f"/api/v1/users/{user.pk}/set-roles/",
            {"roles": [Role.ADMIN], "reason": "Подмена", "expected_revision": user.session_version},
            format="json",
        ).status_code
        == 403
    )


def test_django_superuser_flag_does_not_grant_business_admin(api_client, user_factory, sign_in):
    user = user_factory("technical", is_superuser=True, is_staff=True)
    sign_in(api_client, user)
    assert api_client.get("/api/v1/users/").status_code == 403


def test_mutations_need_reason_revision_and_revoke_sessions(
    api_client, admin_user, user_factory, sign_in
):
    from rest_framework.test import APIClient

    worker = user_factory("worker", Role.EMPLOYEE)
    worker_client = APIClient(enforce_csrf_checks=True)
    sign_in(worker_client, worker)
    sign_in(api_client, admin_user)
    path = f"/api/v1/users/{worker.pk}/set-active/"
    data = {"expected_revision": worker.session_version, "is_active": False}
    missing = api_client.post(path, {"is_active": False, "reason": "Блокировка"}, format="json")
    assert missing.status_code == 428
    assert missing.json()["code"] == "revision_required"
    assert api_client.post(path, data, format="json").status_code == 400
    result = api_client.post(path, {**data, "reason": "Блокировка"}, format="json")
    assert result.status_code == 200
    assert worker_client.get("/api/v1/auth/me/").status_code == 403
    assert api_client.post(path, {**data, "reason": "Повтор"}, format="json").status_code == 409
    assert AuditLog.objects.filter(action="account.active_changed").count() == 1


def test_last_admin_cannot_be_disabled_or_demoted(api_client, admin_user, sign_in):
    sign_in(api_client, admin_user)
    for action, changes in [
        ("set-active", {"is_active": False}),
        ("set-roles", {"roles": [Role.EMPLOYEE]}),
    ]:
        result = api_client.post(
            f"/api/v1/users/{admin_user.pk}/{action}/",
            {**changes, "expected_revision": admin_user.session_version, "reason": "Проверка"},
            format="json",
        )
        assert result.status_code == 409
        assert result.json()["code"] == "last_admin"


def test_bad_password_rolls_back_and_valid_reset_does_not_leak_secret(
    api_client, admin_user, user_factory, sign_in
):
    worker = user_factory("worker", Role.EMPLOYEE)
    sign_in(api_client, admin_user)
    path = f"/api/v1/users/{worker.pk}/set-password/"
    common = {"expected_revision": worker.session_version, "reason": "Восстановление доступа"}
    assert api_client.post(path, {**common, "password": "123"}, format="json").status_code == 400
    assert AuditLog.objects.count() == 0
    result = api_client.post(
        path, {**common, "password": "A-new-test-passphrase-7!"}, format="json"
    )
    assert result.status_code == 200
    event = AuditLog.objects.get()
    assert "password" not in event.after
    assert "A-new-test-passphrase" not in json.dumps([event.before, event.after])


def test_audit_database_rejects_changes_and_deletes(admin_user):
    event = AuditLog.objects.create(
        actor=admin_user, action="test", object_type="test", object_id="1", reason="Тест"
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        AuditLog.objects.filter(pk=event.pk).update(reason="Подмена")
    with pytest.raises(IntegrityError), transaction.atomic():
        event.delete()
    assert AuditLog.objects.get(pk=event.pk).reason == "Тест"


def test_bootstrap_is_explicit_one_time_and_audited():
    with patch(
        "apps.accounts.management.commands.bootstrap_admin.getpass", return_value=TEST_PASSWORD
    ):
        call_command(
            "bootstrap_admin", username="first-admin", email="first@example.test", stdout=StringIO()
        )
        with pytest.raises(CommandError):
            call_command(
                "bootstrap_admin",
                username="second-admin",
                email="second@example.test",
                stdout=StringIO(),
            )
    assert User.objects.count() == 1
    user = User.objects.get()
    assert list(user.groups.values_list("name", flat=True)) == [Role.ADMIN]
    assert AuditLog.objects.count() == 1


def test_audit_failure_rolls_back_account_change(admin_user, user_factory):
    from apps.accounts.services import change_account

    worker = user_factory("worker", Role.EMPLOYEE)
    old_revision = worker.session_version
    with patch("apps.accounts.services.record", side_effect=RuntimeError("Audit unavailable")):
        with pytest.raises(RuntimeError):
            change_account(
                actor=admin_user,
                account_id=worker.pk,
                expected_revision=old_revision,
                reason="Блокировка",
                kind="active",
                value=False,
            )
    worker.refresh_from_db()
    assert worker.is_active and worker.session_version == old_revision
    assert AuditLog.objects.count() == 0


def test_missing_system_role_prevents_partial_account_creation(admin_user):
    from django.contrib.auth.models import Group

    from apps.accounts.services import create_account
    from common.errors import Conflict

    Group.objects.filter(name=Role.EMPLOYEE).delete()
    with pytest.raises(Conflict):
        create_account(
            actor=admin_user,
            username="must-not-exist",
            email="missing@example.test",
            password=TEST_PASSWORD,
            roles=[Role.EMPLOYEE],
            reason="Приём",
        )
    assert not User.objects.filter(username="must-not-exist").exists()
    assert AuditLog.objects.count() == 0
