from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.db import IntegrityError, transaction

from apps.accounts.roles import Role
from apps.audit.models import AuditLog
from apps.departments.models import ManagerScope
from apps.directories.models import WorkType
from apps.time_entries.models import (
    EmployeeDay,
    IdempotencyRequest,
    TimeEntry,
    TimeEntryRevision,
)
from apps.time_entries.services import mutate_time
from apps.timesheets.models import ReportingPeriod, Timesheet
from common.dates import business_today

pytestmark = pytest.mark.django_db


def write(client, path, payload, *, method="post", key=None):
    return getattr(client, method)(
        path, payload, format="json", HTTP_IDEMPOTENCY_KEY=str(key or uuid4())
    )


def create(client, payload, **kwargs):
    result = write(client, "/api/v1/time-entries/", payload, **kwargs)
    assert result.status_code == 201, result.content
    return result.json()


def test_time_crud_retries_day_totals_and_immutable_history(api_client, sign_in, time_data):
    user, employee, data = time_data
    sign_in(api_client, user)
    key = uuid4()
    first = create(api_client, data, key=key)
    assert create(api_client, data, key=key) == first
    entry = first["entries"][0]
    assert entry["employee_id"] == employee.pk
    assert first["days"][0]["total_minutes"] == 60
    assert first["days"][0]["warnings"] == ["below_norm"]
    path = f"/api/v1/time-entries/{entry['id']}/"
    updated = write(
        api_client, path, {"expected_revision": 1, "duration_minutes": 480}, method="patch"
    )
    assert updated.status_code == 200, updated.content
    assert updated.json()["days"][0]["warnings"] == []
    assert (
        write(
            api_client, path, {"expected_revision": 1, "comment": "Старая ревизия"}, method="patch"
        ).status_code
        == 409
    )
    delete_key = uuid4()
    deleted = write(api_client, path, {"expected_revision": 2}, method="delete", key=delete_key)
    assert deleted.status_code == 200, deleted.content
    assert (
        write(api_client, path, {"expected_revision": 2}, method="delete", key=delete_key).json()
        == deleted.json()
    )
    assert api_client.get(path).status_code == 404
    assert deleted.json()["days"][0]["total_minutes"] == 0
    assert deleted.json()["days"][0]["revision"] == 3
    assert TimeEntry.objects.get().is_deleted
    assert TimeEntryRevision.objects.count() == 3
    assert TimeEntryRevision.objects.order_by("revision").last().payload["is_deleted"]
    assert AuditLog.objects.filter(object_type="time_entries.TimeEntry").count() == 3


@pytest.mark.parametrize("minutes", [0, -1, 1441, 1.5, 60.0, "60", True])
def test_minutes_are_strict_positive_integers(api_client, sign_in, time_data, minutes):
    user, _, data = time_data
    sign_in(api_client, user)
    assert (
        write(
            api_client, "/api/v1/time-entries/", {**data, "duration_minutes": minutes}
        ).status_code
        == 400
    )
    assert (
        TimeEntry.objects.count()
        == EmployeeDay.objects.count()
        == Timesheet.objects.count()
        == IdempotencyRequest.objects.count()
        == 0
    )


def test_future_dates_owner_injection_and_missing_period_are_rejected(
    api_client, sign_in, time_data
):
    user, _, data = time_data
    sign_in(api_client, user)
    for field, value in [
        ("employee_id", 999),
        ("source", "manager"),
        ("created_by_id", 999),
        ("revision", 100),
    ]:
        assert write(api_client, "/api/v1/time-entries/", {**data, field: value}).status_code == 400
    assert (
        write(
            api_client,
            "/api/v1/time-entries/",
            {**data, "work_date": (business_today() + timedelta(days=1)).isoformat()},
        ).status_code
        == 400
    )
    ReportingPeriod.objects.all().delete()
    assert write(api_client, "/api/v1/time-entries/", data).status_code == 400
    assert TimeEntry.objects.count() == 0


def test_missing_key_and_key_reuse_with_changed_body(api_client, sign_in, time_data):
    user, _, data = time_data
    sign_in(api_client, user)
    missing = api_client.post("/api/v1/time-entries/", data, format="json")
    assert missing.status_code == 428
    assert missing.json()["code"] == "idempotency_key_required"
    key = uuid4()
    create(api_client, data, key=key)
    conflict = write(
        api_client, "/api/v1/time-entries/", {**data, "duration_minutes": 120}, key=key
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "idempotency_conflict"
    assert TimeEntry.objects.count() == IdempotencyRequest.objects.count() == 1


def test_employee_cannot_read_or_mutate_foreign_ids_even_in_bulk(
    api_client, sign_in, time_data, user_factory, employee_factory, departments
):
    from datetime import date

    user, _, data = time_data
    other = user_factory("foreign", Role.EMPLOYEE)
    employee_factory(other, departments[1])
    foreign = mutate_time(
        actor=other,
        route="test",
        key=uuid4(),
        payload={"create": [{**data, "work_date": date.fromisoformat(data["work_date"])}]},
    )["entries"][0]
    sign_in(api_client, user)
    path = f"/api/v1/time-entries/{foreign['id']}/"
    assert api_client.get(path).status_code == 404
    assert (
        api_client.get("/api/v1/time-entries/", {"employee_id": foreign["employee_id"]}).json()[
            "count"
        ]
        == 0
    )
    assert (
        write(
            api_client, path, {"expected_revision": 1, "comment": "Чужое"}, method="patch"
        ).status_code
        == 404
    )
    assert write(api_client, path, {"expected_revision": 1}, method="delete").status_code == 404
    result = write(
        api_client,
        "/api/v1/time-entries/bulk/",
        {"create": [data], "delete": [{"id": foreign["id"], "expected_revision": 1}]},
    )
    assert result.status_code == 404
    assert TimeEntry.objects.count() == 1


def test_manager_scope_reason_and_cached_response_are_rechecked(
    api_client, sign_in, time_data, user_factory, departments
):
    _, employee, data = time_data
    manager = user_factory("time-manager", Role.MANAGER)
    scope = ManagerScope.objects.create(manager=manager, department=departments[0])
    sign_in(api_client, manager)
    path = f"/api/v1/employees/{employee.pk}/time-entries/"
    assert write(api_client, path, data).status_code == 400
    key = uuid4()
    payload = {**data, "reason": "Ввод по заявке сотрудника"}
    result = write(api_client, path, payload, key=key)
    assert result.status_code == 201, result.content
    assert result.json()["entries"][0]["source"] == "manager"
    scope.valid_from = business_today() - timedelta(days=1)
    scope.valid_to = business_today()
    scope.save()
    assert write(api_client, path, payload, key=key).status_code == 404
    assert api_client.get("/api/v1/time-entries/").json()["count"] == 0


def test_accountant_can_read_all_but_only_write_own_time(
    api_client, sign_in, time_data, user_factory
):
    _, employee, data = time_data
    accountant = user_factory("time-accountant", Role.ACCOUNTANT)
    sign_in(api_client, accountant)
    assert (
        write(
            api_client,
            f"/api/v1/employees/{employee.pk}/time-entries/",
            {**data, "reason": "Попытка"},
        ).status_code
        == 403
    )


@pytest.mark.parametrize("state", ["PENDING_APPROVAL", "APPROVED", "CLOSED"])
def test_locked_timesheet_cannot_be_edited_even_by_admin(
    api_client, sign_in, time_data, admin_user, state
):
    user, employee, data = time_data
    sign_in(api_client, user)
    entry = create(api_client, data)["entries"][0]
    Timesheet.objects.update(status=state)
    sign_in(api_client, admin_user)
    result = write(
        api_client,
        f"/api/v1/time-entries/{entry['id']}/",
        {"expected_revision": 1, "duration_minutes": 120, "reason": "Коррекция"},
        method="patch",
    )
    assert result.status_code == 409
    assert TimeEntry.objects.get().duration_minutes == 60
    assert (
        write(
            api_client,
            f"/api/v1/employees/{employee.pk}/time-entries/",
            {**data, "reason": "Дополнение"},
        ).status_code
        == 409
    )


def test_closed_period_blocks_writes_and_returned_sheet_allows_them(api_client, sign_in, time_data):
    user, _, data = time_data
    sign_in(api_client, user)
    create(api_client, data)
    Timesheet.objects.update(status="RETURNED")
    create(api_client, data)
    ReportingPeriod.objects.update(status="CLOSED")
    assert write(api_client, "/api/v1/time-entries/", data).status_code == 409
    assert TimeEntry.objects.count() == 2


def test_bulk_limit_checks_final_state_and_rolls_back_invalid_batch(api_client, sign_in, time_data):
    user, _, data = time_data
    sign_in(api_client, user)
    entry = create(api_client, {**data, "duration_minutes": 1000})["entries"][0]
    too_many = write(
        api_client,
        "/api/v1/time-entries/bulk/",
        {"create": [{**data, "duration_minutes": 300}, {**data, "duration_minutes": 200}]},
    )
    assert too_many.status_code == 400
    assert TimeEntry.objects.count() == 1 and EmployeeDay.objects.get().revision == 1
    replace = write(
        api_client,
        "/api/v1/time-entries/bulk/",
        {
            "create": [{**data, "duration_minutes": 1440}],
            "delete": [{"id": entry["id"], "expected_revision": 1}],
        },
    )
    assert replace.status_code == 200, replace.content
    assert replace.json()["days"][0]["total_minutes"] == 1440
    assert TimeEntry.objects.filter(is_deleted=False).count() == 1


def test_invalid_reference_rolls_back_earlier_bulk_creates(api_client, sign_in, time_data):
    user, _, data = time_data
    sign_in(api_client, user)
    result = write(
        api_client, "/api/v1/time-entries/bulk/", {"create": [data, {**data, "service_id": 999999}]}
    )
    assert result.status_code == 400
    misplaced_reason = write(
        api_client,
        "/api/v1/time-entries/bulk/",
        {
            "delete": [
                {"id": 999999, "expected_revision": 1, "reason": "Причина должна быть у пакета"}
            ]
        },
    )
    assert misplaced_reason.status_code == 400
    assert (
        TimeEntry.objects.count()
        == TimeEntryRevision.objects.count()
        == AuditLog.objects.count()
        == 0
    )
    assert (
        Timesheet.objects.count()
        == EmployeeDay.objects.count()
        == IdempotencyRequest.objects.count()
        == 0
    )


def test_copy_day_is_atomic_idempotent_and_checks_source_revision(api_client, sign_in, time_data):
    user, _, data = time_data
    sign_in(api_client, user)
    yesterday = business_today() - timedelta(days=1)
    source = create(api_client, {**data, "work_date": yesterday.isoformat()})
    payload = {
        "source_date": yesterday.isoformat(),
        "target_date": data["work_date"],
        "expected_source_revision": source["days"][0]["revision"],
    }
    key = uuid4()
    result = write(api_client, "/api/v1/time-entries/copy-day/", payload, key=key)
    assert result.status_code == 200, result.content
    assert (
        write(api_client, "/api/v1/time-entries/copy-day/", payload, key=key).json()
        == result.json()
    )
    assert TimeEntry.objects.count() == 2
    create(api_client, {**data, "work_date": yesterday.isoformat()})
    assert write(api_client, "/api/v1/time-entries/copy-day/", payload).status_code == 409
    assert TimeEntry.objects.count() == 3


def test_move_between_months_revises_both_days_and_sheets(api_client, sign_in, time_data):
    user, _, data = time_data
    sign_in(api_client, user)
    entry = create(api_client, data)["entries"][0]
    earlier = business_today().replace(day=1) - timedelta(days=1)
    result = write(
        api_client,
        f"/api/v1/time-entries/{entry['id']}/",
        {"expected_revision": 1, "work_date": earlier.isoformat()},
        method="patch",
    )
    assert result.status_code == 200, result.content
    assert sorted(day["total_minutes"] for day in result.json()["days"]) == [0, 60]
    assert Timesheet.objects.count() == 2
    assert TimeEntry.objects.get().timesheet.period.month == earlier.replace(day=1)


def test_unallocated_policy_and_archived_reference_rules(
    api_client, sign_in, time_data, admin_user
):
    user, _, data = time_data
    sign_in(api_client, user)
    empty = {**data, "service_id": None, "concessionaire_id": None}
    assert write(api_client, "/api/v1/time-entries/", empty).status_code == 400
    sign_in(api_client, admin_user)
    settings = api_client.patch(
        "/api/v1/time-entry-settings/",
        {
            "expected_revision": 1,
            "reason": "Внутренние работы",
            "allow_unallocated_service": True,
            "allow_unallocated_concessionaire": True,
        },
        format="json",
    )
    assert settings.status_code == 200, settings.content
    sign_in(api_client, user)
    entry = create(api_client, empty)["entries"][0]
    assert entry["labels"]["service_name"] == "Не распределено"
    assert (
        api_client.patch(
            "/api/v1/time-entry-settings/",
            {"expected_revision": 2, "reason": "Подмена", "allow_unallocated_service": False},
            format="json",
        ).status_code
        == 403
    )
    WorkType.objects.filter(pk=data["work_type_id"]).update(is_active=False)
    assert (
        write(
            api_client,
            f"/api/v1/time-entries/{entry['id']}/",
            {"expected_revision": 1, "comment": "Уточнение"},
            method="patch",
        ).status_code
        == 200
    )
    assert write(api_client, "/api/v1/time-entries/", empty).status_code == 400


def test_database_guards_history_and_cross_employee_links(
    api_client, sign_in, time_data, user_factory, employee_factory, departments
):
    user, _, data = time_data
    sign_in(api_client, user)
    create(api_client, data)
    other = employee_factory(user_factory("other-db", Role.EMPLOYEE), departments[1])
    other_day = EmployeeDay.objects.create(employee=other, work_date=business_today())
    for model, values in [
        (TimeEntryRevision, {"payload": {}}),
        (IdempotencyRequest, {"response": {}}),
        (TimeEntry, {"duration_minutes": 0}),
        (TimeEntry, {"day": other_day}),
    ]:
        with pytest.raises(IntegrityError), transaction.atomic():
            model.objects.update(**values)


def test_audit_failure_rolls_back_time_and_idempotency(time_data):
    from datetime import date

    user, _, data = time_data
    data = {**data, "work_date": date.fromisoformat(data["work_date"])}
    with patch("apps.time_entries.services.record", side_effect=RuntimeError("Audit unavailable")):
        with pytest.raises(RuntimeError):
            mutate_time(actor=user, route="test", key=uuid4(), payload={"create": [data]})
    assert (
        TimeEntry.objects.count()
        == TimeEntryRevision.objects.count()
        == IdempotencyRequest.objects.count()
        == 0
    )
    assert Timesheet.objects.count() == EmployeeDay.objects.count() == 0


def test_hr_changes_cannot_invalidate_recorded_dates(
    api_client, sign_in, time_data, admin_user, departments
):
    user, employee, data = time_data
    sign_in(api_client, user)
    create(api_client, data)
    sign_in(api_client, admin_user)
    path = f"/api/v1/employees/{employee.pk}/"
    common = {"expected_revision": employee.revision, "reason": "Кадровая корректировка"}
    assert (
        api_client.patch(
            path,
            {**common, "end_date": (business_today() - timedelta(days=1)).isoformat()},
            format="json",
        ).status_code
        == 409
    )
    assert (
        api_client.post(
            path + "transfer/",
            {
                **common,
                "effective_from": data["work_date"],
                "department_id": departments[1].pk,
                "position_id": employee.assignments.get().position_id,
            },
            format="json",
        ).status_code
        == 409
    )


def test_period_creation_is_explicit_admin_only_and_handles_leap_month(
    api_client, sign_in, admin_user, user_factory
):
    sign_in(api_client, user_factory("period-reader", Role.EMPLOYEE))
    body = {"month": "2024-02-01", "reason": "Открытие месяца"}
    assert api_client.post("/api/v1/periods/", body, format="json").status_code == 403
    sign_in(api_client, admin_user)
    result = api_client.post("/api/v1/periods/", body, format="json")
    assert result.status_code == 201, result.content
    assert result.json()["end_date"] == "2024-02-29"
    assert api_client.post("/api/v1/periods/", body, format="json").status_code == 400
    assert (
        api_client.post(
            "/api/v1/periods/", {**body, "month": "2024-03-15"}, format="json"
        ).status_code
        == 400
    )
    assert AuditLog.objects.get().action == "period.created"


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("same_key", [False, True])
def test_parallel_writes_respect_daily_limit_and_idempotency(time_data, same_key):
    from concurrent.futures import ThreadPoolExecutor
    from datetime import date
    from threading import Barrier

    from django.db import close_old_connections, connections
    from rest_framework.exceptions import ValidationError

    user, _, data = time_data
    payload = {
        "create": [
            {**data, "work_date": date.fromisoformat(data["work_date"]), "duration_minutes": 800}
        ]
    }
    barrier = Barrier(2)
    shared_key = uuid4()

    def send(index):
        close_old_connections()
        try:
            barrier.wait(timeout=10)
            result = mutate_time(
                actor=user,
                route="parallel",
                key=shared_key if same_key else uuid4(),
                payload=payload,
            )
            return result["entries"][0]["id"]
        except ValidationError:
            return None
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(send, range(2)))
    if same_key:
        assert results[0] == results[1] and results[0] is not None
    else:
        assert sum(result is not None for result in results) == 1
    assert TimeEntry.objects.count() == IdempotencyRequest.objects.count() == 1
    assert TimeEntry.objects.get().duration_minutes == 800
    assert EmployeeDay.objects.get().revision == 1
    from apps.calculations.models import DayCalculationCache

    cache = DayCalculationCache.objects.get()
    assert cache.day_revision == 1
    assert cache.payload["weighted_minutes"] == "800.000000"
