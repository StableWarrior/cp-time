import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def production_check(**overrides):
    environment = {
        **os.environ,
        "DJANGO_SETTINGS_MODULE": "config.settings.production",
        "DJANGO_SECRET_KEY": "test-only-production-configuration-" * 3,
        "DJANGO_ALLOWED_HOSTS": "cp-time.example.test",
        "DJANGO_CSRF_TRUSTED_ORIGINS": "https://cp-time.example.test",
        **overrides,
    }
    return subprocess.run(
        [sys.executable, "manage.py", "check", "--deploy", "--fail-level", "WARNING"],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
    )


def test_production_deployment_checks():
    result = production_check()
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    "overrides",
    [
        {"DJANGO_SECRET_KEY": ""},
        {"DJANGO_SECRET_KEY": "short"},
        {"DJANGO_ALLOWED_HOSTS": "*"},
        {"DJANGO_CSRF_TRUSTED_ORIGINS": "http://cp-time.example.test"},
    ],
)
def test_unsafe_production_configuration_fails_closed(overrides):
    assert production_check(**overrides).returncode != 0


def test_incoming_correlation_header_is_not_trusted(client):
    response = client.get("/api/v1/health/live/", HTTP_X_CORRELATION_ID="untrusted-client-input")
    assert response["X-Correlation-ID"] != "untrusted-client-input"


def test_json_log_has_utc_timestamp_and_does_not_dump_extra_attributes():
    import logging

    from common.logging import JsonFormatter

    record = logging.LogRecord("test", logging.INFO, "", 0, "healthy", (), None)
    record.cookie = "secret-cookie"
    value = json.loads(JsonFormatter().format(record))
    assert value["message"] == "healthy"
    assert value["timestamp"].endswith("+00:00")
    assert "secret-cookie" not in json.dumps(value)
