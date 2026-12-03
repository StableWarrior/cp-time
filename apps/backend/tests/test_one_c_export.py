import json
from datetime import timedelta
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
from unittest.mock import patch
from urllib.parse import unquote

import pytest
from openpyxl import load_workbook
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.accounts.roles import Role
from apps.audit.models import AuditLog
from apps.departments.models import ManagerScope
from apps.directories.models import RateType, Service
from apps.employees.models import EmployeeAssignmentHistory
from apps.reports.one_c import FORMAT_VERSION
from apps.reports.services import export_xlsx
from apps.reports.summary import summary_report
from common.dates import business_today
from common.errors import Conflict
from tests.test_monthly_report import write
from tests.test_timesheet_workflow import approved, close

pytestmark = pytest.mark.django_db
MONTH = business_today().replace(day=1)
HEADERS = ("таб.ном", "сотрудник", "сервис", "концедент", "%")


@pytest.fixture
def workflow_data(time_data, admin_user, user_factory, departments):
    from tests.test_timesheet_workflow import workflow_data as fixture

    return fixture.__wrapped__(time_data, admin_user, user_factory, departments)


def exported(actor, **kwargs):
    result = export_xlsx(actor=actor, kind="one_c", month=kwargs.pop("month", MONTH), **kwargs)
    book = load_workbook(BytesIO(result[0]), data_only=False)
    return book, result


def test_one_c_schema_types_rounding_and_literal_strings(time_data, admin_user):
    owner, employee, body = time_data
    employee.personnel_number = "000017"
    employee.save()
    hostile = '=HYPERLINK("https://invalid.example/","click")'
    services = [
        Service.objects.create(code=f"ONE-C-{i}", name=hostile if i == 0 else f"Сервис {i}")
        for i in range(3)
    ]
    for service in services:
        write(owner, body, duration_minutes=1, service_id=service.pk)
    book, result = exported(admin_user)
    assert book.sheetnames == ["лист1"]
    sheet = book.active
    assert sheet.max_column == 5 and sheet.max_row == 4
    assert tuple(cell.value for cell in sheet[1]) == HEADERS
    assert all(sheet.cell(row, 1).value == "000017" for row in range(2, 5))
    assert all(sheet.cell(row, col).data_type == "s" for row in range(2, 5) for col in range(1, 5))
    assert sheet["C2"].value == hostile
    assert all(sheet.cell(row, 5).data_type == "n" for row in range(2, 5))
    shares = [Decimal(str(sheet.cell(row, 5).value)) for row in range(2, 5)]
    assert sorted(shares) == [Decimal("33.33"), Decimal("33.33"), Decimal("33.34")]
    assert sum(shares) == 100
    assert sheet["E2"].number_format == "0.00"
    assert not sheet.merged_cells and sheet.freeze_panes == "A2"
    assert all(cell.data_type not in {"f", "e"} for row in sheet for cell in row)
    metadata = json.loads(book.properties.description)
    assert metadata["Формат"] == FORMAT_VERSION
    assert metadata["Начало периода"] == str(MONTH)
    assert metadata["Статус"] == "Предварительный"
    assert result[1] == "для 1С (предварительно).xlsx"


def test_one_c_filters_keep_full_weighted_denominator(time_data, admin_user):
    owner, _, body = time_data
    service = Service.objects.create(code="PART", name="Второй проект")
    overtime = RateType.objects.get(code="OVERTIME")
    write(owner, body, duration_minutes=120, rate_type_id=overtime.pk)
    write(owner, body, duration_minutes=120, rate_type_id=overtime.pk, service_id=service.pk)
    book, _ = exported(admin_user, service_id=service.pk)
    assert book.active.max_row == 2
    assert book.active["E2"].value == 50
    metadata = json.loads(book.properties.description)
    assert "420.000000" in metadata["Базы процентов сотрудников (приведённые минуты)"]


def test_one_c_merges_assignments_without_changing_percentages(time_data, admin_user):
    owner, employee, body = time_data
    previous = (MONTH - timedelta(days=1)).replace(day=1)
    transfer = previous + timedelta(days=14)
    assignment = employee.assignments.get()
    assignment.valid_to = transfer
    assignment.save()
    EmployeeAssignmentHistory.objects.create(
        employee=employee,
        department=assignment.department,
        position=assignment.position,
        schedule=assignment.schedule,
        valid_from=transfer,
    )
    write(owner, body, work_date=previous, duration_minutes=60)
    write(owner, body, work_date=transfer, duration_minutes=120)
    summary = summary_report(
        actor=admin_user, date_from=previous, date_to=MONTH - timedelta(days=1)
    )
    assert len(summary["employees"][0]["rows"]) == 2
    book, _ = exported(admin_user, month=previous)
    assert book.active.max_row == 2
    assert book.active["E2"].value == 100


def test_one_c_all_pages_and_no_phantom_rows(
    time_data, admin_user, user_factory, employee_factory, departments
):
    empty, _ = exported(admin_user)
    assert empty.active.max_row == 1
    assert tuple(cell.value for cell in empty.active[1]) == HEADERS
    write(time_data[0], time_data[2], duration_minutes=1)
    for index in range(11):
        user = user_factory(f"one-c-worker-{index}", Role.EMPLOYEE)
        employee_factory(user, departments[0], number=f"ONE-C-{index:02}")
        write(user, time_data[2], duration_minutes=1)
    book, _ = exported(admin_user)
    assert book.active.max_row == 13
    assert len({row[0] for row in list(book.active.values)[1:]}) == 12
    assert all(row[4] == 100 for row in list(book.active.values)[1:])


def test_one_c_scope_and_owner_denial(
    time_data, admin_user, user_factory, employee_factory, departments
):
    owner, employee, body = time_data
    write(owner, body)
    other = user_factory("foreign-one-c", Role.EMPLOYEE)
    foreign = employee_factory(other, departments[1])
    write(other, body)
    manager = user_factory("manager-one-c", Role.MANAGER)
    ManagerScope.objects.create(manager=manager, department=departments[0])
    book, _ = exported(manager)
    assert book.active.max_row == 2
    assert book.active["A2"].value == employee.personnel_number
    with pytest.raises(NotFound):
        exported(manager, employee_id=foreign.pk)
    with pytest.raises(PermissionDenied):
        exported(owner)
    assert exported(admin_user)[0].active.max_row == 3


def test_one_c_closed_snapshot_and_final_guard(workflow_data):
    data = workflow_data
    month = data["period"].month
    with pytest.raises(Conflict):
        exported(data["admin"], month=month, final=True)
    approved(data)
    with pytest.raises(Conflict):
        exported(data["admin"], month=month, final=True)
    close(data)
    first, result = exported(data["accountant"], month=month, final=True)
    Service.objects.filter(pk=data["body"]["service_id"]).update(name="Новое название")
    second, repeated = exported(data["accountant"], month=month, final=True)
    assert list(first.active.values) == list(second.active.values)
    assert result[1] == "для 1С.xlsx" and result[3] == repeated[3]
    assert json.loads(second.properties.description)["Статус"] == "Снимок закрытого периода"


def test_one_c_http_csrf_month_contract_audit_and_hash(api_client, sign_in, time_data, admin_user):
    write(time_data[0], time_data[2])
    path = "/api/v1/reports/export-xlsx/"
    body = {"kind": "one_c", "month": str(MONTH)}
    sign_in(api_client, admin_user)
    api_client.credentials()
    assert api_client.post(path, body, format="json").status_code == 403
    token = api_client.get("/api/v1/auth/csrf/").json()["csrf_token"]
    api_client.credentials(HTTP_X_CSRFTOKEN=token)
    for invalid in [{"kind": "one_c"}, {**body, "date_from": str(MONTH)}, {**body, "page": 1}]:
        assert api_client.post(path, invalid, format="json").status_code == 400
    response = api_client.post(path, body, format="json")
    assert response.status_code == 200
    assert "для 1С (предварительно).xlsx" in unquote(response["Content-Disposition"])
    assert response["X-File-SHA256"] == sha256(response.content).hexdigest()
    event = AuditLog.objects.get(object_id=response["X-Export-ID"])
    assert event.after["format_version"] == FORMAT_VERSION
    assert event.after["input_hash"] == response["X-Report-Hash"]
    assert event.after["file_sha256"] == response["X-File-SHA256"]
    assert event.after["kind"] == "one_c"
    before = AuditLog.objects.count()
    with patch("apps.reports.services.record", side_effect=RuntimeError("Audit failure")):
        with pytest.raises(RuntimeError):
            exported(admin_user)
    assert AuditLog.objects.count() == before
