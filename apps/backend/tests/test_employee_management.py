from datetime import timedelta
from unittest.mock import patch

import pytest
from rest_framework.test import APIClient

from apps.accounts.roles import Role
from apps.audit.models import AuditLog
from apps.departments.models import ManagerScope
from apps.directories.models import Position
from apps.employees.models import Employee, NaturalPerson
from common.dates import business_today

pytestmark = pytest.mark.django_db


@pytest.fixture
def hiring_data(departments):
    department, _ = departments
    person = NaturalPerson.objects.create(first_name="Иван", last_name="Тестов")
    position = Position.objects.create(code="p", name="Инженер")
    return {
        "person_id": person.pk,
        "personnel_number": "00017",
        "start_date": (business_today() - timedelta(days=30)).isoformat(),
        "department_id": department.pk,
        "position_id": position.pk,
        "reason": "Приём",
    }


def hire(client, data):
    result = client.post("/api/v1/employees/", data, format="json")
    assert result.status_code == 201, result.content
    return result.json()


def test_hire_transfer_preserves_history_and_labels(
    api_client, admin_user, sign_in, hiring_data, departments
):
    sign_in(api_client, admin_user)
    employee = hire(api_client, hiring_data)
    path = f"/api/v1/employees/{employee['id']}/"
    a, b = departments
    tomorrow = business_today() + timedelta(days=1)
    payload = {
        "expected_revision": employee["revision"],
        "reason": "Перевод",
        "department_id": b.pk,
        "position_id": hiring_data["position_id"],
        "effective_from": tomorrow.isoformat(),
    }
    result = api_client.post(path + "transfer/", payload, format="json")
    assert result.status_code == 200, result.content
    assert result.json()["assignment"]["department_id"] == a.pk
    assert api_client.post(path + "transfer/", payload, format="json").status_code == 409
    assert (
        api_client.patch(
            f"/api/v1/departments/{b.pk}/",
            {"name": "Новое имя", "reason": "Переименование", "expected_revision": b.revision},
            format="json",
        ).status_code
        == 200
    )
    future = api_client.get(path, {"as_of": tomorrow.isoformat()}).json()
    assert future["assignment"]["department_id"] == b.pk
    assert future["assignment"]["department_name"] == b.name
    history = api_client.get(path + "assignments/").json()["results"]
    assert len(history) == 2
    assert history[0]["valid_to"] == tomorrow.isoformat() == history[1]["valid_from"]
    assert AuditLog.objects.filter(action="employee.transferred").count() == 1


def test_failed_transfer_and_bad_hire_leave_no_partial_changes(
    api_client, admin_user, sign_in, hiring_data, departments
):
    sign_in(api_client, admin_user)
    bad = api_client.post(
        "/api/v1/employees/", {**hiring_data, "end_date": "2020-01-01"}, format="json"
    )
    assert bad.status_code == 400 and Employee.objects.count() == 0
    employee = hire(api_client, hiring_data)
    _, b = departments
    b.is_active = False
    b.save()
    result = api_client.post(
        f"/api/v1/employees/{employee['id']}/transfer/",
        {
            "expected_revision": employee["revision"],
            "reason": "Перевод",
            "department_id": b.pk,
            "position_id": hiring_data["position_id"],
            "effective_from": business_today().isoformat(),
        },
        format="json",
    )
    assert result.status_code == 400
    stored = Employee.objects.get()
    assert stored.revision == employee["revision"] and stored.assignments.get().valid_to is None
    assert AuditLog.objects.count() == 1


def test_account_binding_revokes_old_and_new_sessions(
    api_client, admin_user, user_factory, sign_in, hiring_data
):
    first = user_factory("first", Role.EMPLOYEE)
    second = user_factory("second", Role.EMPLOYEE)
    first_client, second_client = (
        APIClient(enforce_csrf_checks=True),
        APIClient(enforce_csrf_checks=True),
    )
    sign_in(first_client, first)
    sign_in(second_client, second)
    sign_in(api_client, admin_user)
    employee = hire(api_client, {**hiring_data, "user_id": first.pk})
    assert first_client.get("/api/v1/auth/me/").status_code == 403
    sign_in(first_client, first)
    assert first_client.get("/api/v1/employees/").json()["count"] == 1
    result = api_client.post(
        f"/api/v1/employees/{employee['id']}/set-user/",
        {
            "user_id": second.pk,
            "expected_revision": employee["revision"],
            "reason": "Исправление связи",
        },
        format="json",
    )
    assert result.status_code == 200
    assert first_client.get("/api/v1/auth/me/").status_code == 403
    assert second_client.get("/api/v1/auth/me/").status_code == 403
    sign_in(second_client, second)
    assert second_client.get("/api/v1/employees/").json()["results"][0]["id"] == employee["id"]


def test_archive_preserves_history_and_requires_person_before_restore(
    api_client, admin_user, sign_in, hiring_data
):
    sign_in(api_client, admin_user)
    employee = hire(api_client, hiring_data)
    path = f"/api/v1/employees/{employee['id']}/"
    person_path = f"/api/v1/people/{employee['person_id']}/"
    reason = {"expected_revision": 1, "reason": "Архив"}
    assert api_client.post(person_path + "archive/", reason, format="json").status_code == 409
    archived = api_client.post(path + "archive/", reason, format="json")
    assert archived.status_code == 200 and not archived.json()["is_active"]
    assert api_client.get(path + "assignments/").json()["count"] == 1
    assert api_client.delete(path).status_code == 405
    assert api_client.post(person_path + "archive/", reason, format="json").status_code == 200
    restore = {"expected_revision": archived.json()["revision"], "reason": "Восстановление"}
    assert api_client.post(path + "restore/", restore, format="json").status_code == 400
    assert (
        api_client.post(
            person_path + "restore/",
            {"expected_revision": 2, "reason": "Восстановление"},
            format="json",
        ).status_code
        == 200
    )
    assert api_client.post(path + "restore/", restore, format="json").status_code == 200


def test_employee_end_date_closes_assignment_and_rejects_invalid_dates(
    api_client, admin_user, sign_in, hiring_data
):
    sign_in(api_client, admin_user)
    employee = hire(api_client, hiring_data)
    path = f"/api/v1/employees/{employee['id']}/"
    today = business_today()
    result = api_client.patch(
        path,
        {"expected_revision": 1, "reason": "Окончание работы", "end_date": today.isoformat()},
        format="json",
    )
    assert result.status_code == 200
    assert Employee.objects.get().assignments.get().valid_to == today + timedelta(days=1)
    assert (
        api_client.patch(
            path,
            {"expected_revision": 2, "reason": "Ошибка", "end_date": "2020-01-01"},
            format="json",
        ).status_code
        == 400
    )
    assert (
        api_client.patch(
            path,
            {"expected_revision": 2, "reason": "Подмена", "person_id": employee["person_id"]},
            format="json",
        ).status_code
        == 400
    )


def test_manager_cannot_read_assignment_history_outside_scope(
    api_client, user_factory, employee_factory, departments, sign_in
):
    a, b = departments
    employee = employee_factory(user_factory("worker", Role.EMPLOYEE), a)
    first = employee.assignments.get()
    first.valid_to = business_today()
    first.save()
    employee.assignments.create(department=b, position=first.position, valid_from=business_today())
    manager = user_factory("manager", Role.MANAGER)
    ManagerScope.objects.create(manager=manager, department=a)
    sign_in(api_client, manager)
    path = f"/api/v1/employees/{employee.pk}/assignments/"
    assert api_client.get(path).status_code == 404
    past = api_client.get(path, {"as_of": "2025-01-02"})
    assert past.status_code == 200
    assert [row["department_id"] for row in past.json()["results"]] == [a.pk]


def test_employee_audit_failure_rolls_back_hire_and_assignment(admin_user, hiring_data):
    from datetime import date

    from apps.employees.services import create_employee

    data = {**hiring_data, "start_date": date.fromisoformat(hiring_data["start_date"])}
    data.pop("reason")
    with patch("apps.employees.services.record", side_effect=RuntimeError("Audit failed")):
        with pytest.raises(RuntimeError):
            create_employee(actor=admin_user, values=data, reason="Приём")
    assert Employee.objects.count() == 0
