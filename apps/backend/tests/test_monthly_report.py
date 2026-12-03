from datetime import date, timedelta
from uuid import uuid4

import pytest
from django.db import transaction

from apps.accounts.roles import Role
from apps.departments.models import ManagerScope
from apps.directories.models import RateType, Service
from apps.directories.services import change_catalog
from apps.employees.models import EmployeeAssignmentHistory
from apps.reports.dataset import calendar_days, measure
from apps.reports.selectors import monthly_report
from apps.time_entries.models import TimeEntryPolicy
from apps.time_entries.services import mutate_time
from common.dates import business_today
from tests.test_timesheet_workflow import approved, close

pytestmark = pytest.mark.django_db


def write(user, body, **values):
    body = {**body, **values}
    if isinstance(body["work_date"], str):
        body["work_date"] = date.fromisoformat(body["work_date"])
    return mutate_time(actor=user, route="monthly-test", key=uuid4(), payload={"create": [body]})[
        "entries"
    ][0]


def report(client, actor, month, **query):
    client.force_authenticate(user=actor)
    response = client.get("/api/v1/reports/monthly/", {"month": month, **query})
    assert response.status_code == 200, response.content
    assert "no-store" in response["Cache-Control"]
    return response.json()


@pytest.mark.parametrize(
    "month,count",
    [
        (date(2024, 2, 1), 29),
        (date(2025, 2, 1), 28),
        (date(2026, 4, 1), 30),
        (date(2026, 1, 1), 31),
    ],
)
def test_calendar_days_and_exact_minutes(month, count):
    days = calendar_days(month)
    assert len(days) == count
    assert days[-1]["day"] == count
    assert all(row["is_weekend"] == (row["weekday"] >= 6) for row in days)
    assert measure(61) == {"minutes": 61, "hours": "1:01"}


def test_same_cell_sums_actual_minutes_and_keeps_tariffs_separate(
    api_client, time_data, admin_user
):
    user, employee, body = time_data
    first = write(user, body, duration_minutes=61)
    second = write(user, body, duration_minutes=29)
    overtime = RateType.objects.get(code="OVERTIME")
    write(user, body, duration_minutes=30, rate_type_id=overtime.pk)
    data = report(api_client, admin_user, business_today().replace(day=1))
    assert data["total"] == {"minutes": 120, "hours": "2:00"}
    assert data["source"] == "live" and data["preview"]
    assert data["count"] == 1
    group = data["groups"][0]
    assert group["employee_id"] == employee.pk
    assert len(group["rows"]) == 2
    regular = next(row for row in group["rows"] if row["rate_code"] == "REGULAR")
    cell = regular["cells"][business_today().day - 1]
    assert cell == {"minutes": 90, "hours": "1:30", "entry_ids": [first["id"], second["id"]]}
    assert sum(row["total"]["minutes"] for row in group["rows"]) == group["total"]["minutes"]
    assert data["department_totals"][0]["total"] == data["total"]
    filtered = report(api_client, admin_user, data["month"], rate_type_id=overtime.pk)
    assert filtered["total"]["minutes"] == 30
    assert len(filtered["entries"]) == 1


def test_empty_cells_empty_sheet_and_deleted_records(api_client, time_data, admin_user):
    user, employee, body = time_data
    entry = write(user, body)
    mutate_time(
        actor=user,
        route="monthly-delete",
        key=uuid4(),
        payload={"delete": [{"id": entry["id"], "expected_revision": entry["revision"]}]},
    )
    data = report(api_client, admin_user, business_today().replace(day=1))
    assert data["count"] == 1 and data["total"] == {"minutes": 0, "hours": "0:00"}
    assert data["groups"][0]["cells"] == [None] * len(data["days"])
    assert data["groups"][0]["rows"] == data["entries"] == []
    assert (
        report(api_client, admin_user, data["month"], service_id=body["service_id"])["count"] == 0
    )
    empty = report(api_client, admin_user, "2020-02-01")
    assert len(empty["days"]) == 29 and empty["period_id"] is None
    assert empty["groups"] == [] and empty["total"]["minutes"] == 0


def test_pagination_preserves_full_selection_totals(
    api_client, time_data, admin_user, user_factory, employee_factory, departments
):
    user, _, body = time_data
    write(user, body, duration_minutes=10)
    for index in range(2):
        owner = user_factory(f"report-{index}", Role.EMPLOYEE)
        employee_factory(owner, departments[0], number=f"PAGE-{index}")
        write(owner, body, duration_minutes=20)
    first = report(api_client, admin_user, business_today().replace(day=1), page_size=1)
    second = report(api_client, admin_user, first["month"], page_size=1, page=2)
    assert first["count"] == second["count"] == 3
    assert first["total"]["minutes"] == second["total"]["minutes"] == 50
    assert first["input_hash"] == second["input_hash"]
    assert first["page_total"]["minutes"] + second["page_total"]["minutes"] <= 50
    assert first["groups"][0]["employee_id"] != second["groups"][0]["employee_id"]
    assert all(row["employee_id"] == first["groups"][0]["employee_id"] for row in first["entries"])
    assert (
        api_client.get(
            "/api/v1/reports/monthly/", {"month": first["month"], "page": 4, "page_size": 1}
        ).status_code
        == 404
    )
    found = report(api_client, admin_user, first["month"], search="PAGE-1")
    assert found["count"] == 1 and found["total"]["minutes"] == 20


def test_roles_foreign_ids_and_transfer_scope(
    api_client, time_data, admin_user, user_factory, departments
):
    owner, employee, body = time_data
    month = business_today().replace(day=1) - timedelta(days=1)
    month = month.replace(day=1)
    assignment = employee.assignments.get()
    assignment.valid_to = month + timedelta(days=15)
    assignment.save()
    EmployeeAssignmentHistory.objects.create(
        employee=employee,
        department=departments[1],
        position=assignment.position,
        valid_from=assignment.valid_to,
    )
    write(owner, body, work_date=month, duration_minutes=30)
    write(owner, body, work_date=month + timedelta(days=16), duration_minutes=40)
    manager = user_factory("report-manager", Role.MANAGER)
    ManagerScope.objects.create(manager=manager, department=departments[0])
    assert report(api_client, manager, month)["count"] == 0
    assert (
        api_client.get(
            "/api/v1/reports/monthly/", {"month": month, "employee_id": employee.pk}
        ).status_code
        == 404
    )
    ManagerScope.objects.create(manager=manager, department=departments[1])
    allowed = report(api_client, manager, month)
    assert allowed["count"] == 1 and len(allowed["groups"]) == 2
    assert allowed["total"]["minutes"] == 70
    assert (
        report(api_client, manager, month, department_id=departments[0].pk)["total"]["minutes"]
        == 30
    )
    accountant = user_factory("report-accountant", Role.ACCOUNTANT)
    assert report(api_client, accountant, month)["total"]["minutes"] == 70
    api_client.force_authenticate(user=owner)
    assert api_client.get("/api/v1/reports/monthly/", {"month": month}).status_code == 403
    api_client.force_authenticate(user=None)
    assert api_client.get("/api/v1/reports/monthly/", {"month": month}).status_code == 403


@pytest.fixture
def workflow_data(time_data, admin_user, user_factory, departments):
    from tests.test_timesheet_workflow import workflow_data as fixture

    return fixture.__wrapped__(time_data, admin_user, user_factory, departments)


def test_closed_report_uses_snapshot_names_and_entries(api_client, workflow_data):
    d = workflow_data
    approved(d)
    close(d)
    before = report(api_client, d["admin"], d["period"].month)
    assert before["source"] == "snapshot" and not before["preview"]
    assert before["closure_id"] is not None
    person = d["employee"].person
    service = Service.objects.get(pk=d["body"]["service_id"])
    for obj, values in [
        (person, {"last_name": "Переименован"}),
        (service, {"name": "Новое имя сервиса"}),
        (d["employee"].assignments.get().department, {"name": "Новое имя подразделения"}),
    ]:
        change_catalog(
            actor=d["admin"],
            model=type(obj),
            values=values,
            pk=obj.pk,
            expected_revision=obj.revision,
            reason="Проверка исторического отчёта",
        )
    after = report(api_client, d["admin"], d["period"].month)
    for key in ["groups", "entries", "total", "input_hash", "department_totals"]:
        assert before[key] == after[key]
    assert (
        report(
            api_client, d["admin"], d["period"].month, search=before["groups"][0]["employee_name"]
        )["count"]
        == 1
    )


def test_nullable_dimensions_are_not_dropped(api_client, time_data, admin_user):
    owner, _, body = time_data
    policy = TimeEntryPolicy.objects.get(pk=1)
    policy.allow_unallocated_service = True
    policy.allow_unallocated_concessionaire = True
    policy.save()
    write(owner, body, service_id=None, concessionaire_id=None, duration_minutes=1)
    data = report(
        api_client, admin_user, business_today().replace(day=1), service_id=0, concessionaire_id=0
    )
    assert data["total"] == {"minutes": 1, "hours": "0:01"}
    assert data["groups"][0]["rows"][0]["service_id"] is None


def test_report_query_validation_and_status_filter(api_client, time_data, admin_user):
    owner, _, body = time_data
    write(owner, body)
    month = business_today().replace(day=1)
    assert report(api_client, admin_user, month, status="APPROVED")["count"] == 0
    for params in [
        {"month": "2026-11-02"},
        {"page": 0},
        {"page_size": 21},
        {"status": "invalid"},
        {"unexpected": "field"},
    ]:
        assert (
            api_client.get("/api/v1/reports/monthly/", {"month": month, **params}).status_code
            == 400
        )


@pytest.mark.django_db(transaction=True)
def test_report_waits_for_committed_month(time_data, admin_user):
    from concurrent.futures import ThreadPoolExecutor
    from queue import Queue
    from threading import Event
    from time import monotonic, sleep

    from django.db import close_old_connections, connection, connections

    user, _, body = time_data
    written, release = Event(), Event()
    reader_pid = Queue()

    def writer():
        close_old_connections()
        try:
            with transaction.atomic():
                write(user, body, duration_minutes=61)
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
            return monthly_report(actor=admin_user, month=business_today().replace(day=1))
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        writing = pool.submit(writer)
        try:
            assert written.wait(timeout=10)
            reading = pool.submit(reader)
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
            assert waiting and not reading.done()
        finally:
            release.set()
        writing.result(timeout=10)
        result = reading.result(timeout=10)
    assert result["total"] == {"minutes": 61, "hours": "1:01"}
    assert result["entries"][0]["duration_minutes"] == 61
