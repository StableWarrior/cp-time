from datetime import timedelta

import pytest
from django.contrib.auth.models import Group, Permission
from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import LoginBucket, User
from apps.accounts.roles import Role
from apps.accounts.throttling import client_ip
from tests.conftest import TEST_PASSWORD

pytestmark = pytest.mark.django_db


def test_login_csrf_rotation_me_and_logout(api_client, user_factory, sign_in):
    user = user_factory("employee", Role.EMPLOYEE)
    session = api_client.session
    session["anonymous"] = "before-login"
    session.save()
    old_key = session.session_key
    result = sign_in(api_client, user)
    assert api_client.cookies["sessionid"].value != old_key
    assert api_client.cookies["sessionid"]["httponly"]
    assert api_client.cookies["sessionid"]["samesite"] == "Lax"
    assert result.json()["user"]["roles"] == [Role.EMPLOYEE]
    assert "password" not in result.json()["user"]
    assert api_client.get("/api/v1/auth/me/").json()["id"] == user.pk
    assert api_client.post("/api/v1/auth/logout/", {}, format="json").status_code == 204
    assert api_client.get("/api/v1/auth/me/").status_code == 403


def test_anonymous_login_requires_csrf(api_client, user_factory):
    user = user_factory("employee", Role.EMPLOYEE)
    response = api_client.post(
        "/api/v1/auth/login/", {"username": user.username, "password": TEST_PASSWORD}, format="json"
    )
    assert response.status_code == 403
    assert response.json()["code"] == "csrf_failed"
    assert LoginBucket.objects.count() == 0


def test_forged_origin_and_missing_csrf_on_logout(api_client, user_factory, sign_in):
    user = user_factory("employee", Role.EMPLOYEE)
    sign_in(api_client, user)
    assert (
        api_client.post(
            "/api/v1/auth/logout/", {}, format="json", HTTP_ORIGIN="https://attacker.test"
        ).status_code
        == 403
    )
    api_client.credentials()
    assert api_client.post("/api/v1/auth/logout/", {}, format="json").status_code == 403
    assert api_client.get("/api/v1/auth/me/").status_code == 200


def test_unknown_wrong_and_inactive_credentials_have_same_public_error(api_client, user_factory):
    active = user_factory("active", Role.EMPLOYEE)
    inactive = user_factory("inactive", Role.EMPLOYEE, is_active=False)
    token = api_client.get("/api/v1/auth/csrf/").json()["csrf_token"]
    errors = []
    for name, password in [
        ("missing", TEST_PASSWORD),
        (active.username, "wrong"),
        (inactive.username, TEST_PASSWORD),
    ]:
        result = api_client.post(
            "/api/v1/auth/login/",
            {"username": name, "password": password},
            format="json",
            HTTP_X_CSRFTOKEN=token,
        )
        assert result.status_code == 403
        errors.append((result.json()["code"], result.json()["message"]))
    assert len(set(errors)) == 1
    assert errors[0][0] == "invalid_credentials"


def test_postgres_throttle_and_window_expiry(api_client, settings):
    settings.AUTH_LOGIN_ACCOUNT_LIMIT = 2
    token = api_client.get("/api/v1/auth/csrf/").json()["csrf_token"]

    def attempt():
        return api_client.post(
            "/api/v1/auth/login/",
            {"username": "unknown", "password": "wrong"},
            format="json",
            HTTP_X_CSRFTOKEN=token,
        )

    assert attempt().status_code == 403
    assert attempt().status_code == 403
    blocked = attempt()
    assert blocked.status_code == 429
    assert int(blocked["Retry-After"]) > 0
    assert "unknown" not in str(list(LoginBucket.objects.values()))
    LoginBucket.objects.update(window_started_at=timezone.now() - timedelta(hours=1))
    assert attempt().status_code == 403


def test_ip_budget_prevents_unbounded_account_buckets(api_client, settings):
    settings.AUTH_LOGIN_IP_LIMIT = 1
    token = api_client.get("/api/v1/auth/csrf/").json()["csrf_token"]
    for index, expected in [(1, 403), (2, 429)]:
        result = api_client.post(
            "/api/v1/auth/login/",
            {"username": str(index), "password": "wrong"},
            format="json",
            HTTP_X_CSRFTOKEN=token,
        )
        assert result.status_code == expected
    assert LoginBucket.objects.count() == 2


@pytest.mark.parametrize(
    "change", ["block_reactivate", "password", "role", "permission", "group_permission"]
)
def test_sessions_revoked_for_security_changes(api_client, user_factory, sign_in, change):
    user = user_factory("employee", Role.EMPLOYEE)
    sign_in(api_client, user)
    if change == "block_reactivate":
        User.objects.filter(pk=user.pk).update(is_active=False)
        User.objects.filter(pk=user.pk).update(is_active=True)
    elif change == "password":
        user.set_password("new-test-only-long-password-19")
        user.save(update_fields=["password"])
    elif change == "role":
        user.groups.clear()
    elif change == "permission":
        user.user_permissions.add(Permission.objects.first())
    else:
        Group.objects.get(name=Role.EMPLOYEE).permissions.add(Permission.objects.first())
    assert api_client.get("/api/v1/auth/me/").status_code == 403


def test_session_version_cannot_be_rewound(user_factory):
    user = user_factory("employee", Role.EMPLOYEE)
    old = user.session_version
    User.objects.filter(pk=user.pk).update(session_version=0)
    user.refresh_from_db()
    assert user.session_version == old


def test_unknown_privilege_field_rejected_on_login(api_client):
    token = api_client.get("/api/v1/auth/csrf/").json()["csrf_token"]
    result = api_client.post(
        "/api/v1/auth/login/",
        {"username": "a", "password": "b", "is_superuser": True},
        format="json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert result.status_code == 400
    assert "is_superuser" in result.json()["fields"]


def test_proxy_ip_is_used_only_when_configured(settings, rf):
    request = rf.get(
        "/",
        REMOTE_ADDR="192.0.2.1",
        HTTP_X_REAL_IP="198.51.100.1",
        HTTP_X_FORWARDED_FOR="203.0.113.1",
    )
    settings.AUTH_TRUST_PROXY_IP = False
    assert client_ip(request) == "192.0.2.1"
    settings.AUTH_TRUST_PROXY_IP = True
    assert client_ip(request) == "198.51.100.1"


def test_cleanup_does_not_reset_active_rate_windows():
    now = timezone.now()
    LoginBucket.objects.create(key="a", window_started_at=now, attempts=5)
    LoginBucket.objects.create(key="b", window_started_at=now - timedelta(days=1), attempts=5)
    call_command("cleanup_auth")
    assert list(LoginBucket.objects.values_list("key", flat=True)) == ["a"]


@pytest.mark.parametrize("route", ["login", "logout"])
def test_auth_mutations_never_use_get(api_client, route):
    assert api_client.get(f"/api/v1/auth/{route}/").status_code == 405


def test_logout_is_idempotent_with_valid_csrf():
    client = APIClient(enforce_csrf_checks=True)
    for _ in range(2):
        token = client.get("/api/v1/auth/csrf/").json()["csrf_token"]
        assert (
            client.post(
                "/api/v1/auth/logout/", {}, format="json", HTTP_X_CSRFTOKEN=token
            ).status_code
            == 204
        )


def test_oversized_json_rejected_before_login_attempt(api_client, settings):
    settings.DATA_UPLOAD_MAX_MEMORY_SIZE = 128
    token = api_client.get("/api/v1/auth/csrf/").json()["csrf_token"]
    result = api_client.post(
        "/api/v1/auth/login/",
        {"username": "a", "password": "x" * 200},
        format="json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert result.status_code == 413
    assert result.json()["code"] == "request_too_large"
    assert LoginBucket.objects.count() == 0
