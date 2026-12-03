from datetime import date, timedelta

import pytest
from django.db import IntegrityError, transaction

from apps.accounts.roles import Role
from apps.audit.models import AuditLog
from apps.departments.models import Department, ManagerScope
from apps.employees.models import EmployeeAssignmentHistory
from apps.employees.selectors import can_approve_employee
from common.dates import business_today

pytestmark = pytest.mark.django_db


def ids(response):
    assert response.status_code == 200, response.content
    return {item["id"] for item in response.json()["results"]}


def test_employee_cannot_read_search_or_override_another_employee(
    api_client, user_factory, employee_factory, departments, sign_in
):
    a, b = departments
    own = user_factory("own", Role.EMPLOYEE)
    other = user_factory("other", Role.EMPLOYEE)
    employee = employee_factory(own, a)
    foreign = employee_factory(other, b)
    sign_in(api_client, own)
    assert ids(
        api_client.get("/api/v1/employees/", {"employee_id": foreign.pk, "page_size": 5000})
    ) == {employee.pk}
    assert api_client.get(f"/api/v1/employees/{foreign.pk}/").status_code == 404
    assert ids(api_client.get("/api/v1/employees/", {"search": "other"})) == set()
    assert (
        api_client.post("/api/v1/employees/", {"user_id": other.pk}, format="json").status_code
        == 403
    )


def test_manager_scope_is_explicit_and_descendants_are_opt_in(
    api_client, user_factory, employee_factory, departments, sign_in
):
    a, b = departments
    child = Department.objects.create(code="A-1", name="Дочерний отдел", parent=a)
    manager = user_factory("manager", Role.MANAGER)
    employee = employee_factory(user_factory("a", Role.EMPLOYEE), a)
    nested = employee_factory(user_factory("child", Role.EMPLOYEE), child)
    foreign = employee_factory(user_factory("b", Role.EMPLOYEE), b)
    scope = ManagerScope.objects.create(manager=manager, department=a)
    sign_in(api_client, manager)
    assert ids(api_client.get("/api/v1/employees/")) == {employee.pk}
    assert api_client.get(f"/api/v1/employees/{foreign.pk}/").status_code == 404
    scope.include_descendants = True
    scope.save()
    assert ids(api_client.get("/api/v1/employees/")) == {employee.pk, nested.pk}


@pytest.mark.parametrize("role", [Role.ACCOUNTANT, Role.ADMIN])
def test_company_read_roles_can_read_all_but_mutations_require_admin_and_revision(
    api_client, user_factory, employee_factory, departments, sign_in, role
):
    a, b = departments
    first = employee_factory(user_factory("a", Role.EMPLOYEE), a)
    second = employee_factory(user_factory("b", Role.EMPLOYEE), b)
    reader = user_factory("reader", role)
    sign_in(api_client, reader)
    assert ids(api_client.get("/api/v1/employees/")) == {first.pk, second.pk}
    assert api_client.patch(
        f"/api/v1/employees/{first.pk}/", {"personnel_number": "changed"}, format="json"
    ).status_code == (428 if role == Role.ADMIN else 403)


def test_current_grant_is_required_even_for_historical_queries(
    api_client, user_factory, employee_factory, departments, sign_in
):
    a, _ = departments
    manager = user_factory("manager", Role.MANAGER)
    employee_factory(user_factory("a", Role.EMPLOYEE), a)
    ManagerScope.objects.create(
        manager=manager, department=a, valid_from=date(2025, 1, 1), valid_to=business_today()
    )
    sign_in(api_client, manager)
    assert ids(api_client.get("/api/v1/employees/", {"as_of": "2025-01-02"})) == set()


def test_self_approval_denied_even_with_admin_and_manager_roles(
    user_factory, employee_factory, departments
):
    a, _ = departments
    manager = user_factory("manager", Role.MANAGER, Role.ADMIN)
    own = employee_factory(manager, a)
    subordinate = employee_factory(user_factory("worker", Role.EMPLOYEE), a)
    ManagerScope.objects.create(manager=manager, department=a)
    assert not can_approve_employee(manager, own)
    assert can_approve_employee(manager, subordinate)
    plain_admin = user_factory("admin", Role.ADMIN)
    assert not can_approve_employee(plain_admin, subordinate)


def test_scope_changes_are_audited_and_revoke_session(
    api_client, admin_user, user_factory, departments, sign_in
):
    from rest_framework.test import APIClient

    a, _ = departments
    manager = user_factory("manager", Role.MANAGER)
    manager_client = APIClient(enforce_csrf_checks=True)
    sign_in(manager_client, manager)
    sign_in(api_client, admin_user)
    payload = {
        "expected_revision": manager.session_version,
        "reason": "Назначение руководителя",
        "scopes": [{"department_id": a.pk, "include_descendants": True}],
    }
    result = api_client.post(f"/api/v1/users/{manager.pk}/set-scopes/", payload, format="json")
    assert result.status_code == 200, result.content
    assert ManagerScope.objects.get(manager=manager).department == a
    assert AuditLog.objects.get().action == "account.scopes_changed"
    assert manager_client.get("/api/v1/auth/me/").status_code == 403


def test_assignments_preserve_history_and_cannot_overlap(
    api_client, user_factory, employee_factory, departments, sign_in
):
    a, b = departments
    worker = user_factory("worker", Role.EMPLOYEE)
    employee = employee_factory(worker, a)
    assignment = employee.assignments.get()
    transfer = business_today()
    with pytest.raises(IntegrityError), transaction.atomic():
        EmployeeAssignmentHistory.objects.create(
            employee=employee, department=b, position=assignment.position, valid_from=transfer
        )
    assignment.valid_to = transfer
    assignment.save()
    EmployeeAssignmentHistory.objects.create(
        employee=employee, department=b, position=assignment.position, valid_from=transfer
    )
    sign_in(api_client, worker)
    current = api_client.get(f"/api/v1/employees/{employee.pk}/").json()
    past = api_client.get(
        f"/api/v1/employees/{employee.pk}/", {"as_of": (transfer - timedelta(days=1)).isoformat()}
    ).json()
    assert current["assignment"]["department_id"] == b.pk
    assert past["assignment"]["department_id"] == a.pk


def test_database_prevents_department_cycles(departments):
    a, b = departments
    b.parent = a
    b.save()
    with pytest.raises(IntegrityError), transaction.atomic():
        Department.objects.filter(pk=a.pk).update(parent=b)


def test_unassigned_user_has_no_employee_scope(
    api_client, user_factory, employee_factory, departments, sign_in
):
    a, _ = departments
    employee_factory(user_factory("worker", Role.EMPLOYEE), a)
    unassigned = user_factory("unassigned")
    sign_in(api_client, unassigned)
    assert api_client.get("/api/v1/employees/").status_code == 403


def test_invalid_date_is_structured_error(api_client, user_factory, sign_in):
    sign_in(api_client, user_factory("worker", Role.EMPLOYEE))
    result = api_client.get("/api/v1/employees/", {"as_of": "not-a-date"})
    assert result.status_code == 400
    assert result.json()["code"] == "invalid"
    assert result.json()["correlation_id"]
