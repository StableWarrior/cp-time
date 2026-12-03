import os
from contextlib import contextmanager
from datetime import date
from uuid import uuid4

import pytest
from django.db import ProgrammingError, connection, transaction
from psycopg import sql

from apps.audit.models import AuditLog
from apps.audit.services import record
from apps.time_entries.models import TimeEntry
from apps.time_entries.services import mutate_time
from common.db_privileges import APPEND_ONLY, grant_runtime_permissions, verify_runtime_permissions

pytestmark = pytest.mark.django_db


@pytest.fixture
def lifecycle_data(time_data, admin_user, user_factory, departments):
    # Reuse the lifecycle fixture factory without registering imported tests.
    from tests.test_timesheet_workflow import workflow_data

    return workflow_data.__wrapped__(time_data, admin_user, user_factory, departments)


@contextmanager
def runtime_role():
    role = os.environ.get("POSTGRES_RUNTIME_USER", "cp_time_app")
    grant_runtime_permissions(role)
    with connection.cursor() as cursor:
        cursor.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(role)))
    try:
        yield
    finally:
        with connection.cursor() as cursor:
            cursor.execute("RESET ROLE")


def test_runtime_writes_real_time_and_appends_audit(time_data):
    actor, _, body = time_data
    body = {**body, "work_date": date.fromisoformat(body["work_date"])}
    with runtime_role():
        assert verify_runtime_permissions() == []
        response = mutate_time(
            actor=actor, route="runtime-test", key=uuid4(), payload={"create": [body]}
        )
        assert response["days"][0]["total_minutes"] == 60
        event = record(
            actor=actor,
            action="runtime.checked",
            object_id=actor.pk,
            before={},
            after={"ok": True},
            reason="Изолированная проверка прав",
        )
        assert AuditLog.objects.get(pk=event.pk).after == {"ok": True}
        assert TimeEntry.objects.count() == 1


def test_runtime_completes_approval_close_and_reopen(lifecycle_data):
    from apps.calculations.models import CalculationSnapshot
    from apps.timesheets.workflow import reopen_period
    from tests.test_timesheet_workflow import approved, close, grant_reopen

    d = lifecycle_data
    with runtime_role():
        approved(d)
        period = close(d)
        snapshot_hash = CalculationSnapshot.objects.get().result_hash
        grant_reopen(d)
        reopened = reopen_period(
            actor=d["accountant"],
            pk=period.pk,
            expected_revision=period.revision,
            reason="Проверка ограниченной роли",
        )
        assert reopened.status == "OPEN"
        assert CalculationSnapshot.objects.get().result_hash == snapshot_hash


@pytest.mark.parametrize("table", sorted(APPEND_ONLY))
def test_runtime_cannot_update_delete_or_truncate_history(table):
    with runtime_role():
        for statement in [
            "UPDATE {} SET id=id WHERE false",
            "DELETE FROM {} WHERE false",
            "TRUNCATE TABLE {}",
        ]:
            with pytest.raises(ProgrammingError) as error, transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute(sql.SQL(statement).format(sql.Identifier(table)))
            assert error.value.__cause__.sqlstate == "42501"


@pytest.mark.parametrize(
    "statement",
    [
        "CREATE TABLE public.runtime_should_not_create (id integer)",
        "ALTER TABLE public.audit_auditlog DISABLE TRIGGER ALL",
        "DROP TABLE public.audit_auditlog",
        "SET session_replication_role = replica",
        "UPDATE public.calculations_calculationruleversion SET config_hash=config_hash WHERE false",
        "DELETE FROM public.django_migrations WHERE false",
    ],
)
def test_runtime_cannot_bypass_history_guards(statement):
    with runtime_role():
        with pytest.raises(ProgrammingError) as error, transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(statement)
        assert error.value.__cause__.sqlstate == "42501"
