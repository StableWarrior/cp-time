from datetime import timedelta
from uuid import uuid4

import pytest

from apps.accounts.roles import Role
from apps.departments.models import ManagerScope
from apps.employees.models import Employee
from apps.time_entries.services import mutate_time
from apps.timesheets.models import Timesheet
from tests.test_timesheet_workflow import approved, close, move

pytestmark = pytest.mark.django_db


@pytest.fixture
def workflow_data(time_data, admin_user, user_factory, departments):
    from tests.test_timesheet_workflow import workflow_data as fixture

    return fixture.__wrapped__(time_data, admin_user, user_factory, departments)


def get(client, user, path, **params):
    client.force_authenticate(user=user)
    response = client.get(path, params)
    assert response.status_code == 200, response.content
    return response.json()


def test_queue_filters_and_server_capabilities(api_client, workflow_data):
    d = workflow_data
    sheet = move(d["worker"], d["sheet"], "SUBMITTED")
    params = {"assigned_to_me": True, "month": sheet.period.month, "status": "PENDING_APPROVAL"}
    rows = get(api_client, d["manager"], "/api/v1/timesheets/approval-queue/", **params)
    assert rows["count"] == 1
    item = rows["results"][0]
    assert item["id"] == sheet.pk
    assert item["access"] == {"can_approve": True, "can_return": True, "reason": ""}
    assert item["department_names"] == [d["employee"].assignments.get().department.name]
    assert (
        get(api_client, d["manager"], "/api/v1/timesheets/approval-queue/", search="absent")[
            "count"
        ]
        == 0
    )
    assert (
        get(api_client, d["admin"], "/api/v1/timesheets/approval-queue/", assigned_to_me=True)[
            "count"
        ]
        == 0
    )
    all_rows = get(api_client, d["admin"], "/api/v1/timesheets/approval-queue/")
    assert all_rows["results"][0]["access"]["can_approve"] is False
    for actor in [d["worker"], d["accountant"]]:
        api_client.force_authenticate(user=actor)
        assert api_client.get("/api/v1/timesheets/approval-queue/").status_code == 403


def test_queue_and_review_exclude_foreign_scope(
    api_client, workflow_data, user_factory, employee_factory, departments
):
    d = workflow_data
    foreign = user_factory("foreign-worker", Role.EMPLOYEE)
    employee = employee_factory(foreign, departments[1])
    sheet = Timesheet.objects.create(employee=employee, period=d["period"])
    data = get(
        api_client,
        d["manager"],
        "/api/v1/timesheets/approval-queue/",
        search=employee.personnel_number,
    )
    assert data["count"] == 0
    assert api_client.get(f"/api/v1/timesheets/{sheet.pk}/review/").status_code == 404
    ManagerScope.objects.filter(manager=d["manager"]).delete()
    assert api_client.get(f"/api/v1/timesheets/{d['sheet'].pk}/review/").status_code == 404


def test_review_contains_consistent_calculations_norm_and_paged_comments(api_client, workflow_data):
    d = workflow_data
    mutate_time(
        actor=d["worker"],
        route="review-fixture",
        key=uuid4(),
        payload={
            "create": [
                {**d["body"], "duration_minutes": 1, "comment": f"Comment {index}"}
                for index in range(22)
            ]
        },
    )
    sheet = move(d["worker"], d["sheet"], "SUBMITTED")
    result = get(api_client, d["manager"], f"/api/v1/timesheets/{sheet.pk}/review/")
    assert result["timesheet"]["revision"] == sheet.revision
    assert result["entries"]["count"] == 23
    assert len(result["entries"]["results"]) == 20
    assert result["calculation"]["totals"]["actual_minutes"] == 82
    assert result["days"][0]["total_minutes"] == 82
    assert result["days"][0]["norm_minutes"] == 480
    assert result["calculation"]["provisional"] is True
    second = get(api_client, d["manager"], f"/api/v1/timesheets/{sheet.pk}/review/", page=2)
    assert [entry["comment"] for entry in second["entries"]["results"]] == [
        "Comment 19",
        "Comment 20",
        "Comment 21",
    ]
    assert api_client.get(f"/api/v1/timesheets/{sheet.pk}/review/", {"page": 0}).status_code == 400
    assert api_client.get(f"/api/v1/timesheets/{sheet.pk}/review/", {"page": 3}).status_code == 404


def test_review_respects_state_and_same_person_approval_ban(api_client, workflow_data):
    d = workflow_data
    sheet = d["sheet"]
    path = f"/api/v1/timesheets/{sheet.pk}/review/"
    assert get(api_client, d["manager"], path)["access"]["can_approve"] is False
    move(d["worker"], sheet, "SUBMITTED")
    Employee.objects.create(
        person=d["employee"].person,
        user=d["manager"],
        personnel_number="same-person",
        start_date=d["period"].end_date + timedelta(days=1),
    )
    access = get(api_client, d["manager"], path)["access"]
    assert not access["can_approve"] and not access["can_return"]
    assert "Самосогласование" in access["reason"]


def test_review_approved_and_closed_access(api_client, workflow_data):
    d = workflow_data
    sheet = approved(d)
    path = f"/api/v1/timesheets/{sheet.pk}/review/"
    assert not get(api_client, d["manager"], path)["access"]["can_return"]
    assert get(api_client, d["accountant"], path)["access"]["can_return"]
    close(d)
    for actor in [d["manager"], d["admin"], d["accountant"]]:
        access = get(api_client, actor, path)["access"]
        assert not access["can_return"] and not access["can_approve"]
        assert "Период закрыт" in access["reason"]


def test_queue_requires_scope_for_every_assignment_in_month(api_client, workflow_data, departments):
    from apps.employees.models import EmployeeAssignmentHistory

    d = workflow_data
    assignment = d["employee"].assignments.get()
    assignment.valid_to = d["period"].month + timedelta(days=10)
    assignment.save()
    EmployeeAssignmentHistory.objects.create(
        employee=d["employee"],
        department=departments[1],
        position=assignment.position,
        valid_from=assignment.valid_to,
    )
    rows = get(api_client, d["manager"], "/api/v1/timesheets/approval-queue/")
    assert rows["count"] == 0
    assert api_client.get(f"/api/v1/timesheets/{d['sheet'].pk}/review/").status_code == 404
