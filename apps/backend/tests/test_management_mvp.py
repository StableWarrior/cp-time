from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group

from apps.accounts.models import User
from apps.accounts.roles import Role
from apps.audit.models import AuditLog
from apps.calculations.examples import rule_examples
from apps.calculations.services import create_rule
from apps.departments.models import ManagerScope
from apps.employees.models import Employee, NaturalPerson
from apps.timesheets.models import ReportingPeriod, Timesheet
from common.dates import business_today

pytestmark = pytest.mark.django_db


def onboard_payload(time_data):
    assignment = time_data[1].assignments.get()
    return {
        "person": {"first_name": "Новый", "last_name": "Сотрудник", "middle_name": "Тестовый"},
        "account": {
            "username": "new-worker",
            "email": "worker@example.test",
            "password": "Onboard-test-only-8!passphrase",
        },
        "personnel_number": "NEW-001",
        "start_date": business_today().isoformat(),
        "department_id": assignment.department_id,
        "position_id": assignment.position_id,
        "schedule_id": assignment.schedule_id,
        "reason": "Проверка приёма сотрудника",
    }


def test_onboard_is_atomic_audited_and_password_never_logged(
    api_client, sign_in, admin_user, time_data
):
    sign_in(api_client, admin_user)
    payload = onboard_payload(time_data)
    response = api_client.post("/api/v1/employees/onboard/", payload, format="json")
    assert response.status_code == 201, response.data
    employee = Employee.objects.get(pk=response.data["id"])
    assert employee.person.full_name == "Сотрудник Новый Тестовый"
    assert employee.user.check_password(payload["account"]["password"])
    assert set(employee.user.groups.values_list("name", flat=True)) == {Role.EMPLOYEE}
    assert employee.assignments.get().department_id == payload["department_id"]
    assert payload["account"]["password"] not in str(list(AuditLog.objects.values()))
    assert "password" not in str(response.data)
    before = (
        User.objects.count(),
        NaturalPerson.objects.count(),
        Employee.objects.count(),
        AuditLog.objects.count(),
    )
    payload["account"]["username"] = "must-rollback"
    response = api_client.post("/api/v1/employees/onboard/", payload, format="json")
    assert response.status_code == 400
    assert before == (
        User.objects.count(),
        NaturalPerson.objects.count(),
        Employee.objects.count(),
        AuditLog.objects.count(),
    )
    api_client.credentials()
    assert api_client.post("/api/v1/employees/onboard/", payload, format="json").status_code == 403


@pytest.mark.parametrize("role", [Role.EMPLOYEE, Role.MANAGER, Role.ACCOUNTANT])
def test_only_admin_can_onboard_or_read_user_access(api_client, user_factory, time_data, role):
    actor = user_factory(f"restricted-{role}", role)
    api_client.force_authenticate(actor)
    assert (
        api_client.post(
            "/api/v1/employees/onboard/", onboard_payload(time_data), format="json"
        ).status_code
        == 403
    )
    assert api_client.get(f"/api/v1/users/{actor.pk}/access/").status_code == 403


def test_onboard_accepts_existing_person_and_free_user(
    api_client, admin_user, time_data, user_factory
):
    api_client.force_authenticate(admin_user)
    user = user_factory("existing-user", Role.EMPLOYEE)
    payload = onboard_payload(time_data)
    payload.pop("person")
    payload.pop("account")
    payload.update(person_id=time_data[1].person_id, user_id=user.pk)
    count = NaturalPerson.objects.count()
    response = api_client.post("/api/v1/employees/onboard/", payload, format="json")
    assert response.status_code == 201, response.data
    assert NaturalPerson.objects.count() == count
    assert response.data["user_id"] == user.pk
    payload["person"] = {"first_name": "Неоднозначно", "last_name": "Нельзя"}
    assert api_client.post("/api/v1/employees/onboard/", payload, format="json").status_code == 400


def test_user_picker_search_role_link_and_current_scopes(
    api_client, admin_user, time_data, user_factory, departments
):
    api_client.force_authenticate(admin_user)
    manager = user_factory("manager-picked", Role.MANAGER)
    today = business_today()
    ManagerScope.objects.create(
        manager=manager,
        department=departments[0],
        valid_from=today - timedelta(days=2),
        valid_to=today,
    )
    ManagerScope.objects.create(
        manager=manager, department=departments[1], valid_from=today, include_descendants=True
    )
    result = api_client.get(
        "/api/v1/users/", {"search": "manager-pick", "role": "MANAGER", "unlinked": "true"}
    )
    assert [row["id"] for row in result.data["results"]] == [manager.pk]
    assert not api_client.get("/api/v1/users/", {"search": "time-worker", "unlinked": "true"}).data[
        "results"
    ]
    access = api_client.get(f"/api/v1/users/{manager.pk}/access/")
    assert access.status_code == 200
    assert access.data["scopes"] == [
        {
            "department_id": departments[1].pk,
            "department_name": departments[1].name,
            "include_descendants": True,
        }
    ]
    assert access.data["user"]["revision"] == manager.session_version


def test_approver_picker_excludes_self_foreign_and_inactive(
    api_client, admin_user, time_data, user_factory, departments
):
    owner, employee, _ = time_data
    owner.groups.add(Group.objects.get(name=Role.MANAGER))
    manager = user_factory("eligible", Role.MANAGER)
    foreign = user_factory("foreign", Role.MANAGER)
    inactive = user_factory("inactive", Role.ADMIN, is_active=False)
    for actor, department in [
        (owner, departments[0]),
        (manager, departments[0]),
        (foreign, departments[1]),
    ]:
        ManagerScope.objects.create(manager=actor, department=department)
    period = ReportingPeriod.objects.get(month=business_today().replace(day=1))
    sheet = Timesheet.objects.create(employee=employee, period=period)
    api_client.force_authenticate(admin_user)
    result = api_client.get(f"/api/v1/timesheets/{sheet.pk}/approvers/")
    assert result.status_code == 200
    ids = {item["id"] for item in result.data["results"]}
    assert ids == {admin_user.pk, manager.pk}
    assert not ids & {owner.pk, foreign.pk, inactive.pk}
    assert (
        api_client.get(f"/api/v1/timesheets/{sheet.pk}/approvers/", {"search": "eligible"}).data[
            "count"
        ]
        == 1
    )
    api_client.force_authenticate(manager)
    assert api_client.get(f"/api/v1/timesheets/{sheet.pk}/approvers/").status_code == 403


def test_period_readiness_counts_roster_and_does_not_mutate(
    api_client, admin_user, time_data, user_factory
):
    api_client.force_authenticate(admin_user)
    period = ReportingPeriod.objects.get(month=business_today().replace(day=1))
    path = f"/api/v1/periods/{period.pk}/readiness/"
    before = AuditLog.objects.count()
    result = api_client.get(path)
    assert result.status_code == 200
    assert result.data["expected_count"] == 1 and result.data["missing_count"] == 1
    assert len(result.data["blockers"]) == 3
    assert AuditLog.objects.count() == before and not Timesheet.objects.exists()
    Timesheet.objects.create(employee=time_data[1], period=period)
    result = api_client.get(path)
    assert result.data["missing_count"] == 0 and result.data["counts"]["DRAFT"] == 1
    for role in [Role.EMPLOYEE, Role.MANAGER]:
        api_client.force_authenticate(user_factory(f"readiness-{role}", role))
        assert api_client.get(path).status_code == 403
    api_client.force_authenticate(user_factory("readiness-accountant", Role.ACCOUNTANT))
    assert api_client.get(path).status_code == 200


def test_rule_examples_follow_selected_configuration_without_approval(
    api_client, admin_user, calculation_rule
):
    examples = rule_examples(calculation_rule)
    assert [row["weighted_hours"] for row in examples] == [
        "8.000000",
        "3.000000",
        "7.000000",
        "7.000000",
        "6.000000",
        "16.000000",
    ]
    assert examples[3]["parts_hours"] == ["3.500000", "3.500000"]
    rule = create_rule(
        actor=admin_user,
        reason="Изолированная проверка",
        version="CUSTOM_TEST",
        overtime_first_factor=Decimal("2"),
        overtime_after_factor=Decimal("3"),
    )
    api_client.force_authenticate(admin_user)
    response = api_client.get(f"/api/v1/calculation-rules/{rule.pk}/examples/")
    assert response.status_code == 200 and response.data[2]["weighted_hours"] == "10.000000"
    rule.refresh_from_db()
    assert rule.status == "DRAFT" and rule.approved_at is None
