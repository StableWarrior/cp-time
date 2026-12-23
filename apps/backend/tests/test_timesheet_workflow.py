from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.db import IntegrityError, transaction
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.accounts.roles import Role
from apps.accounts.services import change_account
from apps.approvals.models import TimesheetApproval
from apps.audit.models import AuditLog
from apps.calculations.models import CalculationSnapshot, content_hash
from apps.calculations.services import approve_rule
from apps.departments.models import ManagerScope
from apps.directories.models import Service
from apps.employees.models import EmployeeAssignmentHistory
from apps.time_entries.models import TimeEntry
from apps.time_entries.services import mutate_time
from apps.timesheets.models import PeriodClosure, PeriodReopening, ReportingPeriod, Timesheet
from apps.timesheets.permissions import can_reopen
from apps.timesheets.workflow import close_period, prepare_period, transition
from common.dates import business_today
from common.errors import Conflict
from tests.test_time_entries import write

pytestmark = pytest.mark.django_db


def move(actor, sheet, action, **extra):
    sheet.refresh_from_db()
    return transition(
        actor=actor,
        requests=[{"id": sheet.pk, "expected_revision": sheet.revision}],
        action=action,
        reason="Проверка перехода",
        **extra,
    )[0]


@pytest.fixture
def workflow_data(time_data, admin_user, user_factory, departments):
    worker, employee, body = time_data
    work_date = business_today().replace(day=1) - timedelta(days=1)
    body = {**body, "work_date": work_date}
    result = mutate_time(actor=worker, route="workflow", key=uuid4(), payload={"create": [body]})
    sheet = Timesheet.objects.get(pk=result["entries"][0]["timesheet_id"])
    manager = user_factory("approver", Role.MANAGER)
    ManagerScope.objects.create(manager=manager, department=departments[0])
    accountant = user_factory("closer", Role.ACCOUNTANT)
    sheet = move(admin_user, sheet, "ASSIGNED", approver_id=manager.pk)
    return {
        "worker": worker,
        "employee": employee,
        "body": body,
        "sheet": sheet,
        "period": sheet.period,
        "manager": manager,
        "accountant": accountant,
        "admin": admin_user,
    }


def approved(data, *, approve_config=True):
    sheet = move(data["worker"], data["sheet"], "SUBMITTED")
    sheet = move(data["manager"], sheet, "APPROVED")
    if approve_config:
        rule = data["period"].calculation_rule
        rule.refresh_from_db()
        if rule.status == rule.Status.DRAFT:
            approve_rule(
                actor=data["admin"],
                pk=rule.pk,
                expected_config_hash=rule.config_hash,
                reason="Утверждено в изолированном тесте",
            )
    return sheet


def close(data):
    data["period"].refresh_from_db()
    return close_period(
        actor=data["accountant"],
        pk=data["period"].pk,
        expected_revision=data["period"].revision,
        reason="Закрытие месяца",
    )


def grant_reopen(data):
    user = data["accountant"]
    user.refresh_from_db()
    change_account(
        actor=data["admin"],
        account_id=user.pk,
        expected_revision=user.session_version,
        reason="Доступ к коррекции",
        kind="reopen_permission",
        value=True,
    )
    user.refresh_from_db()


def test_http_submit_return_approve_and_revision_guards(workflow_data, api_client, sign_in):
    d = workflow_data
    sheet = d["sheet"]
    path = f"/api/v1/timesheets/{sheet.pk}/"
    sign_in(api_client, d["worker"])
    assert api_client.post(path + "submit/", {}, format="json").status_code == 428
    result = api_client.post(path + "submit/", {"expected_revision": sheet.revision}, format="json")
    assert result.status_code == 200, result.content
    revision = result.json()["revision"]
    assert result.json()["status"] == "PENDING_APPROVAL"
    assert (
        api_client.post(
            path + "submit/", {"expected_revision": sheet.revision}, format="json"
        ).status_code
        == 409
    )
    entry = TimeEntry.objects.get()
    assert (
        write(
            api_client,
            f"/api/v1/time-entries/{entry.pk}/",
            {"expected_revision": entry.revision, "duration_minutes": 90},
            method="patch",
        ).status_code
        == 409
    )
    assert (
        api_client.post(
            path + "return/", {"expected_revision": revision, "reason": "Самоотзыв"}, format="json"
        ).status_code
        == 403
    )
    sign_in(api_client, d["manager"])
    assert (
        api_client.post(
            path + "return/", {"expected_revision": revision}, format="json"
        ).status_code
        == 400
    )
    returned = api_client.post(
        path + "return/",
        {"expected_revision": revision, "reason": "Уточните работу"},
        format="json",
    )
    assert returned.status_code == 200
    assert returned.json()["return_reason"] == "Уточните работу"
    sheet = move(d["worker"], sheet, "SUBMITTED")
    result = api_client.post(
        path + "approve/", {"expected_revision": sheet.revision}, format="json"
    )
    assert result.status_code == 200, result.content
    assert result.json()["approved_by_id"] == d["manager"].pk
    history = api_client.get(path + "history/").json()["results"]
    assert [row["decision"] for row in history] == [
        "ASSIGNED",
        "SUBMITTED",
        "RETURNED",
        "SUBMITTED",
        "APPROVED",
    ]
    with pytest.raises(IntegrityError), transaction.atomic():
        TimesheetApproval.objects.update(reason="Переписанная история")


@pytest.mark.parametrize("role", [Role.EMPLOYEE, Role.MANAGER, Role.ADMIN])
def test_self_approval_is_denied_for_every_role(workflow_data, role):
    from django.contrib.auth.models import Group

    d = workflow_data
    worker = d["worker"]
    worker.groups.add(Group.objects.get_or_create(name=role)[0])
    worker.refresh_from_db()
    with pytest.raises(ValidationError):
        move(d["admin"], d["sheet"], "ASSIGNED", approver_id=worker.pk)
    sheet = move(worker, d["sheet"], "SUBMITTED")
    # Even a corrupt assignment cannot bypass the service's self check.
    Timesheet.objects.filter(pk=sheet.pk).update(approver=worker)
    with pytest.raises(PermissionDenied):
        move(worker, sheet, "APPROVED")
    sheet.refresh_from_db()
    with pytest.raises(IntegrityError), transaction.atomic():
        TimesheetApproval.objects.create(
            timesheet=sheet,
            input_revision=sheet.revision,
            timesheet_revision=sheet.revision + 1,
            decision="APPROVED",
            before_status="PENDING_APPROVAL",
            after_status="APPROVED",
            actor=worker,
            reason="Попытка обхода",
        )


def test_unassigned_and_revoked_approver_cannot_approve(workflow_data, user_factory):
    d = workflow_data
    sheet = move(d["worker"], d["sheet"], "SUBMITTED")
    with pytest.raises(PermissionDenied):
        move(d["admin"], sheet, "APPROVED")
    with pytest.raises(PermissionDenied):
        move(d["accountant"], sheet, "APPROVED")
    ManagerScope.objects.filter(manager=d["manager"]).delete()
    with pytest.raises(NotFound):
        move(d["manager"], sheet, "APPROVED")
    substitute = user_factory("substitute", Role.ADMIN)
    sheet = move(d["admin"], sheet, "ASSIGNED", approver_id=substitute.pk)
    assert move(substitute, sheet, "APPROVED").status == "APPROVED"


def test_no_manager_access_to_partial_month_metadata(
    workflow_data, departments, api_client, sign_in
):
    d = workflow_data
    assignment = d["employee"].assignments.get()
    split = d["period"].month + timedelta(days=1)
    assignment.valid_to = split
    assignment.save()
    EmployeeAssignmentHistory.objects.create(
        employee=d["employee"],
        department=departments[1],
        position=assignment.position,
        valid_from=split,
    )
    sign_in(api_client, d["manager"])
    assert api_client.get("/api/v1/timesheets/").json()["results"] == []
    assert api_client.get(f"/api/v1/timesheets/{d['sheet'].pk}/history/").status_code == 404
    with pytest.raises(Conflict):
        move(d["worker"], d["sheet"], "SUBMITTED")


def test_close_snapshot_is_exact_immutable_and_scoped(
    workflow_data, api_client, sign_in, user_factory
):
    d = workflow_data
    approved(d)
    period = close(d)
    snap = CalculationSnapshot.objects.get()
    assert period.status == "CLOSED" and period.active_closure_id == snap.closure_id
    assert snap.payload["calculation"]["totals"] == {
        "actual_minutes": 60,
        "weighted_minutes": "60.000000",
    }
    assert content_hash(snap.payload) == snap.result_hash
    assert content_hash(snap.payload["source"]) == snap.input_hash
    before = snap.payload
    Service.objects.filter(pk=d["body"]["service_id"]).update(name="Новое имя")
    snap.refresh_from_db()
    assert snap.payload == before
    for model, values in [
        (CalculationSnapshot, {"payload": {}}),
        (PeriodClosure, {"reason": "Перезапись"}),
        (TimesheetApproval, {"reason": "Перезапись"}),
    ]:
        with pytest.raises(IntegrityError), transaction.atomic():
            model.objects.update(**values)
    with pytest.raises(IntegrityError), transaction.atomic():
        TimeEntry.objects.update(duration_minutes=90)
    sign_in(api_client, d["worker"])
    path = f"/api/v1/calculation-snapshots/{snap.pk}/"
    assert api_client.get(path).json()["superseded"] is False
    assert api_client.get(path).json()["payload"] == before
    sign_in(api_client, user_factory("outsider", Role.EMPLOYEE))
    assert api_client.get(path).status_code == 404
    assert (
        api_client.get("/api/v1/calculation-snapshots/", {"timesheet_id": d["sheet"].pk}).json()[
            "results"
        ]
        == []
    )
    sign_in(api_client, d["manager"])
    assert api_client.get(path).status_code == 200
    ManagerScope.objects.filter(manager=d["manager"]).delete()
    assert api_client.get(path).status_code == 404


def test_close_requires_approved_rules_complete_roster_and_ended_month(
    workflow_data, employee_factory, user_factory, departments
):
    d = workflow_data
    approved(d, approve_config=False)
    with pytest.raises(Conflict) as exc:
        close(d)
    assert exc.value.get_codes() == "rule_not_approved"
    rule = d["period"].calculation_rule
    approve_rule(
        actor=d["admin"],
        pk=rule.pk,
        expected_config_hash=rule.config_hash,
        reason="Тестовое утверждение",
    )
    missing = employee_factory(user_factory("missing", Role.EMPLOYEE), departments[1])
    missing.is_active = False
    missing.save()
    with pytest.raises(Conflict) as exc:
        close(d)
    assert exc.value.get_codes() == "roster_incomplete"
    p = prepare_period(
        actor=d["accountant"], pk=d["period"].pk, expected_revision=1, reason="Сверка состава"
    )
    assert Timesheet.objects.filter(period=p, employee=missing).exists()
    with pytest.raises(Conflict) as exc:
        close(d)
    assert exc.value.get_codes() == "unapproved_timesheets"
    current = ReportingPeriod.objects.get(month=business_today().replace(day=1))
    with pytest.raises(Conflict) as exc:
        close_period(
            actor=d["accountant"],
            pk=current.pk,
            expected_revision=current.revision,
            reason="Раннее закрытие",
        )
    assert exc.value.get_codes() == "month_not_finished"
    assert not CalculationSnapshot.objects.exists()


def test_empty_timesheet_cannot_submit_and_owner_cannot_submit_for_other(workflow_data):
    d = workflow_data
    current = ReportingPeriod.objects.get(month=business_today().replace(day=1))
    sheet = Timesheet.objects.create(period=current, employee=d["employee"])
    sheet = move(d["admin"], sheet, "ASSIGNED", approver_id=d["manager"].pk)
    with pytest.raises(Conflict) as exc:
        move(d["worker"], sheet, "SUBMITTED")
    assert exc.value.get_codes() == "empty_timesheet"
    with pytest.raises(PermissionDenied):
        move(d["manager"], d["sheet"], "SUBMITTED")


def test_reopen_requires_explicit_grant_preserves_and_supersedes_snapshots(
    workflow_data, api_client, sign_in
):
    d = workflow_data
    approved(d)
    period = close(d)
    old = CalculationSnapshot.objects.get()
    original_hash = old.result_hash
    sign_in(api_client, d["accountant"])
    path = f"/api/v1/periods/{period.pk}/reopen/"
    body = {"expected_revision": period.revision, "reason": "Исправление"}
    assert api_client.post(path, body, format="json").status_code == 403
    grant_reopen(d)
    assert api_client.get("/api/v1/auth/me/").status_code == 403
    sign_in(api_client, d["accountant"])
    result = api_client.post(path, body, format="json")
    assert result.status_code == 200, result.content
    assert result.json()["active_closure_id"] is None
    assert api_client.post(path, body, format="json").status_code == 409
    sheet = Timesheet.objects.get(pk=d["sheet"].pk)
    assert sheet.status == "RETURNED" and sheet.approved_by_id is None
    assert api_client.get(f"/api/v1/calculation-snapshots/{old.pk}/").json()["superseded"] is True
    entry = TimeEntry.objects.get()
    mutate_time(
        actor=d["worker"],
        route="correct",
        key=uuid4(),
        employee_id=d["employee"].pk,
        payload={
            "update": [
                {"id": entry.pk, "expected_revision": entry.revision, "duration_minutes": 90}
            ]
        },
    )
    approved(d)
    close(d)
    old.refresh_from_db()
    assert old.result_hash == original_hash and content_hash(old.payload) == original_hash
    new = CalculationSnapshot.objects.latest("id")
    assert new.pk != old.pk and new.payload["calculation"]["totals"]["actual_minutes"] == 90
    assert api_client.get(f"/api/v1/calculation-snapshots/{new.pk}/").json()["superseded"] is False
    with pytest.raises(IntegrityError), transaction.atomic():
        PeriodReopening.objects.update(reason="Изменено")


def test_reopen_permission_does_not_follow_superuser_flag(workflow_data):
    d = workflow_data
    user = d["admin"]
    user.is_superuser = True
    user.save()
    user.refresh_from_db()
    assert not can_reopen(user)


def test_rule_approval_api_requires_admin_and_hash(workflow_data, api_client, sign_in):
    d = workflow_data
    rule = d["period"].calculation_rule
    path = f"/api/v1/calculation-rules/{rule.pk}/approve/"
    body = {"expected_config_hash": rule.config_hash, "reason": "Явное утверждение в тесте"}
    sign_in(api_client, d["accountant"])
    assert api_client.post(path, body, format="json").status_code == 403
    sign_in(api_client, d["admin"])
    assert (
        api_client.post(path, {**body, "expected_config_hash": "0" * 64}, format="json").status_code
        == 409
    )
    result = api_client.post(path, body, format="json")
    assert result.status_code == 200 and result.json()["status"] == "APPROVED"
    assert api_client.post(path, body, format="json").status_code == 409
    with pytest.raises(IntegrityError), transaction.atomic():
        type(rule).objects.filter(pk=rule.pk).update(status="DRAFT")


def test_bulk_approval_is_atomic_on_second_failure(
    workflow_data, employee_factory, user_factory, departments, api_client, sign_in
):
    d = workflow_data
    sheet = move(d["worker"], d["sheet"], "SUBMITTED")
    other = employee_factory(user_factory("second", Role.EMPLOYEE), departments[0])
    second = Timesheet.objects.create(period=d["period"], employee=other, approver=d["manager"])
    sign_in(api_client, d["manager"])
    items = [
        {"id": sheet.pk, "expected_revision": sheet.revision},
        {"id": second.pk, "expected_revision": second.revision},
    ]
    result = api_client.post(
        "/api/v1/timesheets/bulk-approve/",
        {"items": items, "reason": "Массовое согласование"},
        format="json",
    )
    assert result.status_code == 409
    sheet.refresh_from_db()
    assert sheet.status == "PENDING_APPROVAL"
    assert not TimesheetApproval.objects.filter(decision="APPROVED").exists()
    assert (
        api_client.post(
            "/api/v1/timesheets/bulk-approve/",
            {"items": [items[0]] * 2, "reason": "Дубликат"},
            format="json",
        ).status_code
        == 400
    )


def test_close_snapshot_failure_rolls_back_entire_period(workflow_data):
    d = workflow_data
    sheet = approved(d)
    count = AuditLog.objects.count()
    with (
        patch(
            "apps.timesheets.workflow.freeze_sheet", side_effect=RuntimeError("Snapshot failure")
        ),
        pytest.raises(RuntimeError),
    ):
        close(d)
    sheet.refresh_from_db()
    d["period"].refresh_from_db()
    assert sheet.status == "APPROVED" and d["period"].status == "OPEN"
    assert PeriodClosure.objects.count() == CalculationSnapshot.objects.count() == 0
    assert AuditLog.objects.count() == count


def test_closed_period_blocks_retroactive_hr_changes(workflow_data, api_client, sign_in):
    d = workflow_data
    approved(d)
    close(d)
    sign_in(api_client, d["admin"])
    employee = d["employee"]
    response = api_client.patch(
        f"/api/v1/employees/{employee.pk}/",
        {
            "expected_revision": employee.revision,
            "reason": "Изменить занятость",
            "end_date": (d["body"]["work_date"] - timedelta(days=1)).isoformat(),
        },
        format="json",
    )
    assert response.status_code == 409
    assert response.json()["code"] == "closed_employment_period"
    assert (
        api_client.patch(
            f"/api/v1/employees/{employee.pk}/",
            {
                "expected_revision": employee.revision,
                "reason": "Недопустимая дата",
                "end_date": "9999-12-31",
            },
            format="json",
        ).status_code
        == 400
    )
    future = business_today() + timedelta(days=1)
    response = api_client.patch(
        f"/api/v1/employees/{employee.pk}/",
        {
            "expected_revision": employee.revision,
            "reason": "Увольнение в будущем",
            "end_date": future.isoformat(),
        },
        format="json",
    )
    assert response.status_code == 200, response.content


def test_transition_audit_failure_rolls_back_decision(workflow_data):
    d = workflow_data
    revision = d["sheet"].revision
    with (
        patch("apps.timesheets.workflow.record", side_effect=RuntimeError("Audit failure")),
        pytest.raises(RuntimeError),
    ):
        move(d["worker"], d["sheet"], "SUBMITTED")
    d["sheet"].refresh_from_db()
    assert d["sheet"].status == "DRAFT" and d["sheet"].revision == revision
    assert not TimesheetApproval.objects.filter(decision="SUBMITTED").exists()


def second_sheet(d, employee_factory, user_factory, departments):
    worker = user_factory("second-worker", Role.EMPLOYEE)
    employee = employee_factory(worker, departments[0])
    result = mutate_time(actor=worker, route="second", key=uuid4(), payload={"create": [d["body"]]})
    sheet = Timesheet.objects.get(pk=result["entries"][0]["timesheet_id"])
    sheet = move(d["admin"], sheet, "ASSIGNED", approver_id=d["manager"].pk)
    return worker, employee, move(worker, sheet, "SUBMITTED")


def test_bulk_success_then_second_snapshot_failure_rolls_everything_back(
    workflow_data, employee_factory, user_factory, departments, api_client, sign_in
):
    d = workflow_data
    first = move(d["worker"], d["sheet"], "SUBMITTED")
    _, _, second = second_sheet(d, employee_factory, user_factory, departments)
    sign_in(api_client, d["manager"])
    body = {
        "items": [
            {"id": sheet.pk, "expected_revision": sheet.revision} for sheet in [first, second]
        ],
        "reason": "Согласование пакета",
    }
    result = api_client.post("/api/v1/timesheets/bulk-approve/", body, format="json")
    assert result.status_code == 200, result.content
    assert {row["status"] for row in result.json()} == {"APPROVED"}
    rule = d["period"].calculation_rule
    approve_rule(
        actor=d["admin"],
        pk=rule.pk,
        expected_config_hash=rule.config_hash,
        reason="Утверждение в тесте",
    )
    from apps.timesheets.workflow import freeze_sheet

    def fail_second(sheet, closure, actor):
        if sheet.pk == second.pk:
            raise RuntimeError("Second snapshot failure")
        return freeze_sheet(sheet, closure, actor)

    with (
        patch("apps.timesheets.workflow.freeze_sheet", side_effect=fail_second),
        pytest.raises(RuntimeError),
    ):
        close(d)
    assert CalculationSnapshot.objects.count() == PeriodClosure.objects.count() == 0
    assert set(Timesheet.objects.values_list("status", flat=True)) == {"APPROVED"}
    assert not TimesheetApproval.objects.filter(decision="CLOSED").exists()
    assert not AuditLog.objects.filter(action="period.closed").exists()


def test_retroactive_new_employment_does_not_change_closed_roster(workflow_data):
    from apps.employees.models import NaturalPerson
    from apps.employees.services import create_employee

    d = workflow_data
    approved(d)
    close(d)
    person = NaturalPerson.objects.create(first_name="Новый", last_name="Сотрудник")
    assignment = d["employee"].assignments.get()
    snapshots = set(CalculationSnapshot.objects.values_list("pk", flat=True))
    create_employee(
        actor=d["admin"],
        reason="Поздний ввод",
        values={
            "person_id": person.pk,
            "personnel_number": "new-retroactive",
            "start_date": d["period"].month,
            "department_id": assignment.department_id,
            "position_id": assignment.position_id,
        },
    )
    assert person.employee_set.exists()
    assert set(CalculationSnapshot.objects.values_list("pk", flat=True)) == snapshots
    d["period"].refresh_from_db()
    assert d["period"].status == ReportingPeriod.Status.CLOSED
    assert not Timesheet.objects.filter(employee__person=person).exists()


def test_self_approval_checks_natural_person_across_employments(workflow_data):
    from apps.employees.models import Employee

    d = workflow_data
    sheet = move(d["worker"], d["sheet"], "SUBMITTED")
    Employee.objects.create(
        person=d["employee"].person,
        user=d["manager"],
        personnel_number="second-employment",
        start_date=business_today(),
    )
    with pytest.raises(PermissionDenied):
        move(d["manager"], sheet, "APPROVED")
    with pytest.raises(IntegrityError), transaction.atomic():
        TimesheetApproval.objects.create(
            timesheet=sheet,
            input_revision=sheet.revision,
            timesheet_revision=sheet.revision + 1,
            decision="APPROVED",
            before_status="PENDING_APPROVAL",
            after_status="APPROVED",
            actor=d["manager"],
            reason="Другое трудоустройство",
        )


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    "scenario", ["edit_submit", "approve_return", "close_return", "double_close"]
)
def test_competing_workflow_operations_serialize(workflow_data, scenario):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from django.db import close_old_connections, connections

    d = workflow_data
    if scenario == "approve_return":
        sheet = move(d["worker"], d["sheet"], "SUBMITTED")
    elif scenario in {"close_return", "double_close"}:
        sheet = approved(d)
    else:
        sheet = d["sheet"]
    revision = sheet.revision
    barrier = Barrier(2)
    entry = TimeEntry.objects.get()

    def compete(index):
        close_old_connections()
        try:
            barrier.wait(timeout=10)
            if scenario == "double_close" or (scenario == "close_return" and index == 0):
                close_period(
                    actor=d["accountant"],
                    pk=d["period"].pk,
                    expected_revision=1,
                    reason="Конкурентное закрытие",
                )
            elif scenario == "edit_submit" and index == 0:
                mutate_time(
                    actor=d["worker"],
                    route="parallel-edit",
                    key=uuid4(),
                    employee_id=d["employee"].pk,
                    payload={
                        "update": [
                            {
                                "id": entry.pk,
                                "expected_revision": entry.revision,
                                "duration_minutes": 90,
                            }
                        ]
                    },
                )
            else:
                action = (
                    "SUBMITTED"
                    if scenario == "edit_submit"
                    else "APPROVED"
                    if scenario == "approve_return" and index == 0
                    else "RETURNED"
                )
                actor = (
                    d["worker"]
                    if scenario == "edit_submit"
                    else d["accountant"]
                    if scenario == "close_return"
                    else d["manager"]
                )
                transition(
                    actor=actor,
                    requests=[{"id": sheet.pk, "expected_revision": revision}],
                    action=action,
                    reason="Конкурентный переход",
                )
            return "ok"
        except Conflict:
            return "conflict"
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(compete, [0, 1]))
    assert sorted(outcomes) == ["conflict", "ok"]
    sheet.refresh_from_db()
    entry.refresh_from_db()
    assert sheet.revision == revision + 1
    if scenario == "edit_submit":
        assert (sheet.status, entry.duration_minutes) in {("DRAFT", 90), ("PENDING_APPROVAL", 60)}
    elif scenario == "approve_return":
        assert sheet.status in {"APPROVED", "RETURNED"}
    else:
        assert sheet.status in {"CLOSED", "RETURNED"}
        assert (
            CalculationSnapshot.objects.count()
            == PeriodClosure.objects.count()
            == int(sheet.status == "CLOSED")
        )
