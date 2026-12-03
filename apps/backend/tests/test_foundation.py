from unittest.mock import patch
from uuid import UUID

import pytest
from django.contrib.auth import get_user_model
from django.db import OperationalError, connection
from rest_framework.settings import api_settings


def test_liveness_requires_no_database(client):
    response = client.get("/api/v1/health/live/")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response["Cache-Control"] == "no-store"
    UUID(response["X-Correlation-ID"])


@pytest.mark.django_db
def test_readiness_uses_real_postgres_and_migrations(client):
    assert connection.vendor == "postgresql"
    assert client.get("/api/v1/health/ready/").status_code == 200


def test_readiness_returns_503_without_leaking_database_error(client):
    with patch(
        "common.selectors.connection.cursor", side_effect=OperationalError("secret-db-host")
    ):
        response = client.get("/api/v1/health/ready/")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable"}
    assert "secret-db-host" not in response.content.decode()


@pytest.mark.django_db
def test_unapplied_migrations_prevent_readiness(client):
    with patch("common.selectors.MigrationExecutor.migration_plan", return_value=[object()]):
        assert client.get("/api/v1/health/ready/").status_code == 503


@pytest.mark.django_db
def test_custom_user_password_and_inactive_account():
    from django.contrib.auth import authenticate

    user = get_user_model().objects.create_user(
        username="foundation-test", password="test-only-123"
    )
    assert user._meta.label == "accounts.User"
    assert user.password != "test-only-123"
    assert user.check_password("test-only-123")
    assert not user.is_staff and not user.is_superuser
    user.is_active = False
    user.save(update_fields=["is_active"])
    assert authenticate(username=user.username, password="test-only-123") is None


def test_session_auth_and_deny_by_default(settings):
    assert [c.__name__ for c in api_settings.DEFAULT_PERMISSION_CLASSES] == ["IsAuthenticated"]
    assert [c.__name__ for c in api_settings.DEFAULT_AUTHENTICATION_CLASSES] == [
        "SessionAuthentication"
    ]
    assert "django.middleware.csrf.CsrfViewMiddleware" in settings.MIDDLEWARE


@pytest.mark.parametrize("path", ["/registration", "/technical-admin/"])
def test_unimplemented_routes_are_not_mocked(client, path):
    assert client.get(path).status_code == 404


def test_health_is_read_only(client):
    assert client.post("/api/v1/health/live/", {}).status_code == 405
