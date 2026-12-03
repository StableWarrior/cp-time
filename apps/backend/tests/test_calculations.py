from datetime import timedelta
from unittest.mock import patch

import pytest
from django.db import IntegrityError, transaction

from apps.accounts.roles import Role
from apps.audit.models import AuditLog
from apps.calculations.models import CalculationRuleVersion, DayCalculationCache
from apps.departments.models import ManagerScope
from apps.directories.models import RateType, Service
from apps.employees.models import EmployeeAssignmentHistory
from apps.time_entries.models import (
    EmployeeDay,
    IdempotencyRequest,
    TimeEntry,
    TimeEntryPolicy,
    TimeEntryRevision,
)
from apps.timesheets.models import Timesheet
from common.dates import business_today
from tests.test_time_entries import create, write

pytestmark = pytest.mark.django_db


def preview(client, data, **extra):
    response = client.get(
        "/api/v1/calculations/preview/",
        {"date_from": data["work_date"], "date_to": data["work_date"], **extra},
    )
    assert response.status_code == 200, response.content
    return response.json()


def overtime_data(data, minutes=120):
    rate, _ = RateType.objects.get_or_create(code="OVERTIME", defaults={"name": "Сверхурочно"})
    return {**data, "rate_type_id": rate.pk, "duration_minutes": minutes}


def test_recalculation_updates_unchanged_lines_cache_and_hashes(api_client, sign_in, time_data):
    user, _, data = time_data
    sign_in(api_client, user)
    data = overtime_data(data)
    first = create(api_client, data)
    first_entry = first["entries"][0]
    assert first["days"][0]["weighted_minutes"] == "180.000000"
    before = preview(api_client, data)
    assert preview(api_client, data) == before
    second = create(api_client, data)
    after = preview(api_client, data)
    assert after["totals"] == {"actual_minutes": 240, "weighted_minutes": "420.000000"}
    assert [line["weighted_minutes"] for line in after["lines"]] == ["210.000000"] * 2
    assert after["input_hash"] != before["input_hash"]
    assert after["result_hash"] != before["result_hash"]
    assert after["provisional"] and after["preview"] and not after["rule_override"]
    assert TimeEntry.objects.get(pk=first_entry["id"]).revision == 1
    cached = DayCalculationCache.objects.get()
    assert cached.day_revision == 2
    assert cached.payload["weighted_minutes"] == "420.000000"
    assert cached.result_hash == second["days"][0]["result_hash"]
    assert (
        api_client.get("/api/v1/time-entries/day/", {"work_date": data["work_date"]}).json()
        == second["days"][0]
    )
    deleted = write(
        api_client,
        f"/api/v1/time-entries/{second['entries'][0]['id']}/",
        {"expected_revision": 1},
        method="delete",
    )
    assert deleted.status_code == 200
    assert deleted.json()["days"][0]["weighted_minutes"] == "180.000000"
    assert preview(api_client, data)["lines"][0]["weighted_minutes"] == "180.000000"


def test_move_recalculates_both_days_and_replay_does_not_write(api_client, sign_in, time_data):
    from uuid import uuid4

    user, _, data = time_data
    sign_in(api_client, user)
    data = overtime_data(data)
    create(api_client, data)
    second = create(api_client, data)["entries"][0]
    key = uuid4()
    moved_date = (business_today() - timedelta(days=1)).isoformat()
    path = f"/api/v1/time-entries/{second['id']}/"
    body = {"expected_revision": 1, "work_date": moved_date}
    response = write(api_client, path, body, method="patch", key=key)
    assert response.status_code == 200, response.content
    assert {day["weighted_minutes"] for day in response.json()["days"]} == {"180.000000"}
    caches = list(DayCalculationCache.objects.order_by("id").values())
    assert len(caches) == 2
    assert write(api_client, path, body, method="patch", key=key).json() == response.json()
    assert list(DayCalculationCache.objects.order_by("id").values()) == caches
    assert (
        preview(api_client, data, date_from=moved_date)["totals"]["weighted_minutes"]
        == "360.000000"
    )


def test_grouping_and_percentages_keep_full_unallocated_denominator(api_client, sign_in, time_data):
    user, _, data = time_data
    sign_in(api_client, user)
    TimeEntryPolicy.objects.filter(pk=1).update(
        allow_unallocated_service=True, allow_unallocated_concessionaire=True
    )
    other = Service.objects.create(code="SECOND", name="Второй")
    for service_id in [None, data["service_id"], other.pk]:
        create(api_client, {**data, "service_id": service_id, "concessionaire_id": None})
    full = preview(api_client, data)
    assert [group["percent"] for group in full["groups"]] == ["33.34", "33.33", "33.33"]
    filtered = preview(api_client, data, service_id=data["service_id"])
    assert filtered["totals"]["actual_minutes"] == 180
    assert filtered["filtered_totals"]["actual_minutes"] == 60
    assert filtered["groups"][0]["percent"] == "33.33"
    assert filtered["input_hash"] == full["input_hash"]
    assert filtered["result_hash"] == full["result_hash"]
    create(api_client, data)
    assert len(preview(api_client, data)["groups"]) == 4  # different concessionaire
    create(api_client, data)
    assert len(preview(api_client, data)["groups"]) == 4  # identical group accumulated


def test_empty_preview_and_invalid_queries(api_client, sign_in, time_data):
    user, _, data = time_data
    sign_in(api_client, user)
    empty = preview(api_client, data)
    assert empty["totals"] == {"actual_minutes": 0, "weighted_minutes": "0.000000"}
    assert empty["groups"] == empty["lines"] == []
    for extra in [
        {"date_from": "2020-01-01"},
        {"date_to": "2020-01-01"},
        {"service_id": "oops"},
        {"weighted_minutes": 100},
    ]:
        assert (
            api_client.get(
                "/api/v1/calculations/preview/",
                {"date_from": data["work_date"], "date_to": data["work_date"], **extra},
            ).status_code
            == 400
        )
    assert (
        api_client.get(
            "/api/v1/calculations/preview/",
            {
                "date_from": data["work_date"],
                "date_to": data["work_date"],
                "rule_version_id": 99999,
            },
        ).status_code
        == 404
    )


def test_preview_scope_rejects_partial_manager_range(
    api_client, sign_in, time_data, user_factory, departments
):
    user, employee, data = time_data
    previous = business_today() - timedelta(days=1)
    assignment = employee.assignments.get()
    assignment.valid_to = business_today()
    assignment.save()
    EmployeeAssignmentHistory.objects.create(
        employee=employee,
        department=departments[1],
        position=assignment.position,
        valid_from=business_today(),
    )
    sign_in(api_client, user)
    create(api_client, data)
    create(api_client, {**data, "work_date": previous.isoformat()})
    manager = user_factory("calc-manager", Role.MANAGER)
    ManagerScope.objects.create(manager=manager, department=departments[1])
    sign_in(api_client, manager)
    assert preview(api_client, data, employee_id=employee.pk)["totals"]["actual_minutes"] == 60
    query = {
        "employee_id": employee.pk,
        "date_from": previous.isoformat(),
        "date_to": data["work_date"],
    }
    assert api_client.get("/api/v1/calculations/preview/", query).status_code == 404
    outsider = user_factory("calc-outsider", Role.EMPLOYEE)
    sign_in(api_client, outsider)
    assert api_client.get("/api/v1/calculations/preview/", query).status_code == 404
    accountant = user_factory("calc-accountant", Role.ACCOUNTANT)
    sign_in(api_client, accountant)
    assert api_client.get("/api/v1/calculations/preview/", query).status_code == 200


def test_new_draft_version_preview_and_period_binding(api_client, sign_in, time_data, admin_user):
    user, _, data = time_data
    sign_in(api_client, user)
    create(api_client, data)
    original = preview(api_client, data)
    sign_in(api_client, admin_user)
    body = {
        "version": "EXPERIMENT_2",
        "regular_factor": "1.250000",
        "reason": "Проверка новой гипотезы",
    }
    response = api_client.post("/api/v1/calculation-rules/", body, format="json")
    assert response.status_code == 201, response.content
    rule = response.json()
    assert rule["status"] == "DRAFT" and rule["approved_at"] is None
    assert AuditLog.objects.filter(
        action="calculation_rule.created", object_id=str(rule["id"])
    ).exists()
    assert api_client.post("/api/v1/calculation-rules/", body, format="json").status_code == 400
    for extra in [
        {"status": "APPROVED"},
        {"regular_factor": 1.25},
        {"regular_factor": "1.1234567"},
        {"config_hash": "f" * 64},
    ]:
        assert (
            api_client.post(
                "/api/v1/calculation-rules/", {**body, "version": "INVALID", **extra}, format="json"
            ).status_code
            == 400
        )
    assert (
        api_client.patch(
            f"/api/v1/calculation-rules/{rule['id']}/", {"regular_factor": "9"}, format="json"
        ).status_code
        == 405
    )
    assert api_client.delete(f"/api/v1/calculation-rules/{rule['id']}/").status_code == 405
    next_month = (business_today().replace(day=28) + timedelta(days=4)).replace(day=1)
    period = api_client.post(
        "/api/v1/periods/",
        {
            "month": next_month.isoformat(),
            "calculation_rule_id": rule["id"],
            "reason": "Новый период",
        },
        format="json",
    )
    assert period.status_code == 201, period.content
    assert period.json()["calculation_rule_id"] == rule["id"]
    sign_in(api_client, user)
    changed = preview(api_client, data, rule_version_id=rule["id"])
    assert changed["rule_override"] and changed["provisional"]
    assert changed["totals"]["weighted_minutes"] == "75.000000"
    assert changed["input_hash"] != original["input_hash"]
    assert preview(api_client, data) == original
    assert DayCalculationCache.objects.get().payload["weighted_minutes"] == "60.000000"
    assert (
        api_client.post(
            "/api/v1/calculation-rules/", {**body, "version": "FORBIDDEN"}, format="json"
        ).status_code
        == 403
    )


def test_rule_configuration_is_immutable_in_database(calculation_rule):
    for values in [{"regular_factor": "9"}, {"version": "REPLACED"}, {"config_hash": "0" * 64}]:
        with pytest.raises(IntegrityError), transaction.atomic():
            CalculationRuleVersion.objects.filter(pk=calculation_rule.pk).update(**values)
    with pytest.raises(IntegrityError), transaction.atomic():
        CalculationRuleVersion.objects.filter(pk=calculation_rule.pk).delete()
    calculation_rule.regular_factor = 7
    with pytest.raises(ValueError, match="повреждена"):
        calculation_rule.rules()


def test_calculation_failure_rolls_back_entire_time_mutation(api_client, sign_in, time_data):
    user, _, data = time_data
    sign_in(api_client, user)
    with patch(
        "apps.calculations.services.recalculate_day",
        side_effect=RuntimeError("calculation failed"),
    ):
        assert write(api_client, "/api/v1/time-entries/", data).status_code == 500
    for model in [
        TimeEntry,
        TimeEntryRevision,
        EmployeeDay,
        Timesheet,
        IdempotencyRequest,
        DayCalculationCache,
    ]:
        assert model.objects.count() == 0
    assert not AuditLog.objects.filter(object_type="time_entries.TimeEntry").exists()


def test_failure_after_first_recalculated_day_restores_old_cache(api_client, sign_in, time_data):
    from apps.calculations.services import recalculate_day

    user, _, data = time_data
    sign_in(api_client, user)
    data = overtime_data(data)
    previous = (business_today() - timedelta(days=1)).isoformat()
    first = create(api_client, {**data, "work_date": previous})["entries"][0]
    create(api_client, data)
    before = list(DayCalculationCache.objects.order_by("id").values())

    def fail_second(day, rule):
        if day.work_date == business_today():
            raise RuntimeError("second day failed")
        return recalculate_day(day, rule)

    with patch("apps.calculations.services.recalculate_day", side_effect=fail_second):
        result = write(
            api_client,
            f"/api/v1/time-entries/{first['id']}/",
            {"expected_revision": 1, "work_date": data["work_date"]},
            method="patch",
        )
    assert result.status_code == 500
    assert list(DayCalculationCache.objects.order_by("id").values()) == before
    assert list(EmployeeDay.objects.values_list("revision", flat=True)) == [1, 1]
    assert TimeEntryRevision.objects.count() == IdempotencyRequest.objects.count() == 2
    assert TimeEntry.objects.get(pk=first["id"]).day.work_date.isoformat() == previous


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("read_mode", ["preview", "day"])
def test_reader_waits_for_committed_day_and_cache(time_data, read_mode):
    from concurrent.futures import ThreadPoolExecutor
    from datetime import date
    from queue import Queue
    from threading import Event
    from time import monotonic, sleep
    from uuid import uuid4

    from django.db import close_old_connections, connection, connections

    from apps.calculations.selectors import preview as read_preview
    from apps.calculations.selectors import read_day
    from apps.time_entries.services import mutate_time

    user, _, data = time_data
    work_date = date.fromisoformat(data["work_date"])
    payload = {"create": [{**overtime_data(data, 240), "work_date": work_date}]}
    written, release = Event(), Event()
    reader_pid = Queue()

    def writer():
        close_old_connections()
        try:
            with transaction.atomic():
                mutate_time(actor=user, route="consistent", key=uuid4(), payload=payload)
                written.set()
                assert release.wait(timeout=15)
        finally:
            connections.close_all()

    def reader():
        close_old_connections()
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_backend_pid()")
                reader_pid.put(cursor.fetchone()[0])
            if read_mode == "preview":
                return read_preview(actor=user, date_from=work_date, date_to=work_date)
            return read_day(actor=user, work_date=work_date)
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        write_future = pool.submit(writer)
        try:
            assert written.wait(timeout=10)
            read_future = pool.submit(reader)
            pid = reader_pid.get(timeout=5)
            waiting = False
            deadline = monotonic() + 5
            while monotonic() < deadline:
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT wait_event_type FROM pg_stat_activity WHERE pid = %s", [pid]
                    )
                    waiting = cursor.fetchone() == ("Lock",)
                if waiting:
                    break
                sleep(0.02)
            assert waiting and not read_future.done()
        finally:
            release.set()
        write_future.result(timeout=10)
        result = read_future.result(timeout=10)
    if read_mode == "preview":
        assert result["totals"] == {"actual_minutes": 240, "weighted_minutes": "420.000000"}
        assert result["days"][0]["revision"] == 1
    else:
        assert result["total_minutes"] == 240 and result["weighted_minutes"] == "420.000000"
        assert result["revision"] == 1
    assert DayCalculationCache.objects.get().payload["weighted_minutes"] == "420.000000"
