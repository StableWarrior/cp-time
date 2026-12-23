from calendar import monthrange
from copy import copy
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
from unittest.mock import patch
from xml.dom.minidom import parseString
from zipfile import ZipFile

import pytest
from openpyxl import load_workbook
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.accounts.roles import Role
from apps.audit.models import AuditLog
from apps.departments.models import ManagerScope
from apps.directories.models import RateType, Service, WorkType
from apps.employees.models import EmployeeAssignmentHistory
from apps.reports.services import export_xlsx
from apps.reports.summary import summary_report
from apps.timesheets.models import Timesheet
from common.dates import business_today
from common.errors import Conflict
from tests.test_monthly_report import write
from tests.test_timesheet_workflow import approved, close

pytestmark = pytest.mark.django_db


@pytest.fixture
def workflow_data(time_data, admin_user, user_factory, departments):
    from tests.test_timesheet_workflow import workflow_data as fixture

    return fixture.__wrapped__(time_data, admin_user, user_factory, departments)


def summary(actor, **kwargs):
    return summary_report(
        actor=actor,
        date_from=kwargs.pop("date_from", business_today().replace(day=1)),
        date_to=kwargs.pop("date_to", business_today()),
        **kwargs,
    )


def workbook(actor, **kwargs):
    data, *_ = export_xlsx(actor=actor, month=business_today().replace(day=1), **kwargs)
    return load_workbook(BytesIO(data), data_only=True), load_workbook(BytesIO(data))


def labelled_row(sheet, label, col=0):
    return next(row for row in sheet if row[col].value == label)


def employee_total_row(sheet):
    return [row for row in sheet.iter_rows() if row[4].value == "итого"][-1]


def employee_total(sheet):
    return employee_total_row(sheet)[5].value


def test_overtime_is_calculated_before_direction_filters(time_data, admin_user):
    owner, _, body = time_data
    overtime = RateType.objects.get(code="OVERTIME")
    second = Service.objects.create(code="SECOND", name="Второй проект")
    write(owner, body, duration_minutes=120, rate_type_id=overtime.pk)
    write(owner, body, duration_minutes=120, rate_type_id=overtime.pk, service_id=second.pk)
    full = summary(admin_user)
    assert full["totals"]["actual_minutes"] == 240
    assert full["totals"]["weighted_minutes"] == "420.000000"
    assert [row["percent"] for row in full["employees"][0]["rows"]] == ["50.00", "50.00"]
    selected = summary(admin_user, service_id=second.pk)
    employee = selected["employees"][0]
    assert selected["totals"]["weighted_minutes"] == "210.000000"
    assert employee["denominator"]["weighted_minutes"] == "420.000000"
    assert employee["selected_percent"] == "50.00"
    assert selected["breakdowns"]["service"][0]["percent"] == "50.00"
    assert selected["preview"] and selected["provisional"]


def test_exact_percentages_groupings_and_company_weighting(
    time_data, admin_user, user_factory, employee_factory, departments
):
    owner, _, body = time_data
    for index in range(3):
        work_type = WorkType.objects.create(code=f"PART{index}", name=f"Вид {index}")
        write(owner, body, duration_minutes=1, work_type_id=work_type.pk)
    other = user_factory("nine-minutes", Role.EMPLOYEE)
    employee_factory(other, departments[0])
    service = Service.objects.create(code="NINE", name="Девять минут")
    write(other, body, duration_minutes=9, service_id=service.pk)
    data = summary(admin_user, grouping="extended")
    parts = data["employees"][0]["rows"]
    assert sorted(row["percent"] for row in parts) == ["33.33", "33.33", "33.34"]
    assert sum(Decimal(row["percent"]) for row in parts) == 100
    assert len(summary(admin_user)["employees"][0]["rows"]) == 1
    assert sorted(row["percent"] for row in data["breakdowns"]["service"]) == ["25.00", "75.00"]
    assert (
        summary(admin_user, work_type_id=parts[0]["work_type_id"])["employees"][0][
            "selected_percent"
        ]
        == parts[0]["percent"]
    )


def test_range_totals_page_invariance_and_empty_sheet(time_data, admin_user):
    owner, employee, body = time_data
    previous = business_today().replace(day=1) - timedelta(days=1)
    write(owner, body, work_date=previous, duration_minutes=30)
    write(owner, body, duration_minutes=61)
    data = summary(admin_user, date_from=previous, page_size=1)
    assert data["totals"]["actual_hours"] == "1:31"
    assert data["totals"]["weighted_hours"] == "1.516667"
    assert data["input_hash"] == summary(admin_user, date_from=previous)["input_hash"]
    empty = summary(
        admin_user, date_from=previous + timedelta(days=1), date_to=previous + timedelta(days=1)
    )
    assert empty["count"] == 1
    assert empty["employees"][0]["selected_percent"] == "0.00"
    assert empty["totals"]["actual_minutes"] == 0
    assert summary(admin_user, employee_id=employee.pk)["count"] == 1


def test_manager_cannot_export_partial_employee_across_months(
    time_data, admin_user, user_factory, departments
):
    owner, employee, body = time_data
    month = business_today().replace(day=1)
    previous = month - timedelta(days=1)
    assignment = employee.assignments.get()
    assignment.valid_to = month
    assignment.save()
    EmployeeAssignmentHistory.objects.create(
        employee=employee,
        department=departments[1],
        position=assignment.position,
        schedule=assignment.schedule,
        valid_from=month,
    )
    write(owner, body, work_date=previous)
    write(owner, body)
    manager = user_factory("summary-manager", Role.MANAGER)
    ManagerScope.objects.create(manager=manager, department=departments[0])
    assert summary(manager, date_from=previous)["count"] == 0
    with pytest.raises(NotFound):
        summary(manager, date_from=previous, employee_id=employee.pk)
    with pytest.raises(NotFound):
        export_xlsx(actor=manager, month=month, employee_id=employee.pk)
    with pytest.raises(PermissionDenied):
        export_xlsx(actor=owner, month=month)


def test_closed_exports_use_immutable_values_and_names(workflow_data):
    d = workflow_data
    approved(d)
    close(d)
    period = d["period"].month
    Service.objects.filter(pk=d["body"]["service_id"]).update(name="Renamed after closure")
    with patch("apps.reports.summary.captured_units", side_effect=AssertionError("Recalculation")):
        data = summary(d["admin"], date_from=period, date_to=d["body"]["work_date"])
        binary, *_ = export_xlsx(actor=d["admin"], month=period, final=True)
    assert data["source"] == "snapshot" and not data["preview"] and not data["provisional"]
    assert data["employees"][0]["rows"][0]["service_name"] == "Сервис"
    book = load_workbook(BytesIO(binary), data_only=True)
    assert book["Приложение 2"]["A22"].value is None
    assert book.custom_doc_props["Статус"].value == "Снимок закрытого периода"
    assert employee_total(book["Приложение 2"]) == 1


def test_final_export_guard_and_audit_are_atomic(time_data, admin_user):
    write(time_data[0], time_data[2])
    before = AuditLog.objects.count()
    with pytest.raises(Conflict) as error:
        export_xlsx(actor=admin_user, month=business_today().replace(day=1), final=True)
    assert error.value.get_codes() == "report_not_final"
    assert AuditLog.objects.count() == before
    with patch("apps.reports.services.record", side_effect=RuntimeError("Audit failure")):
        with pytest.raises(RuntimeError):
            export_xlsx(actor=admin_user, month=business_today().replace(day=1))
    assert AuditLog.objects.count() == before


def test_xlsx_typed_values_cached_totals_and_safe_text(time_data, admin_user):
    owner, _, body = time_data
    hostile = '=HYPERLINK("https://invalid.example/","click")'
    service = Service.objects.create(code="SAFE", name=hostile)
    write(owner, body, duration_minutes=61, service_id=service.pk)
    write(owner, body, duration_minutes=29)
    cached, formulas = workbook(admin_user)
    assert cached.sheetnames == ["Приложение 1", "Приложение 2"]
    for sheet in cached:
        assert not any(cell.data_type == "e" for row in sheet for cell in row)
    for sheet in cached.sheetnames:
        cells = [cell for row in formulas[sheet] for cell in row if cell.value == hostile]
        assert len(cells) == 1 and cells[0].data_type == "s"
    assert cached["Приложение 1"]["AL15"].value == 1.5
    assert formulas["Приложение 1"]["AL15"].value == "=SUM(AL7:AL14)"
    assert employee_total(cached["Приложение 2"]) == 1.5
    total_row = employee_total_row(cached["Приложение 2"])
    assert total_row[6].value == 100
    assert total_row[6].number_format == "0.00"
    expected_day = (
        31 if monthrange(business_today().year, business_today().month)[1] == 31 else None
    )
    assert cached["Приложение 1"]["AK6"].value == expected_day
    assert cached["Приложение 2"]["A19"].value == "СВОД"
    assert all(cached["Приложение 2"].row_dimensions[i].hidden for i in range(1, 19))


def test_export_contains_all_pages(
    time_data, admin_user, user_factory, employee_factory, departments
):
    write(time_data[0], time_data[2], duration_minutes=1)
    for index in range(11):
        owner = user_factory(f"export-{index}", Role.EMPLOYEE)
        employee_factory(owner, departments[0], number=f"ALL-{index:02}")
        write(owner, time_data[2], duration_minutes=1)
    page = summary(admin_user)
    assert page["count"] == 12 and len(page["employees"]) == 10
    cached, _ = workbook(admin_user)
    assert sum(row[4].value == "итого" for row in cached["Приложение 2"]) == 12
    assert not any(row[0].value == "Итого по выборке" for row in cached["Приложение 1"])
    department_total = [
        row[-1].value
        for row in cached["Приложение 1"]
        if isinstance(row[-1].value, int | float) and row[-1].value
    ][-1]
    assert department_total == pytest.approx(0.2)
    assert labelled_row(cached["Приложение 2"], "Итого по выборке", 4)[5].value == pytest.approx(
        0.2
    )


def test_filtered_workbook_agrees_with_summary(time_data, admin_user):
    write(time_data[0], time_data[2], duration_minutes=61)
    service = Service.objects.create(code="FILTER", name="Фильтр")
    write(time_data[0], time_data[2], duration_minutes=29, service_id=service.pk)
    cached, _ = workbook(admin_user, service_id=service.pk)
    assert cached["Приложение 1"]["AL15"].value == pytest.approx(29 / 60)
    assert employee_total(cached["Приложение 2"]) == pytest.approx(29 / 60)
    assert employee_total_row(cached["Приложение 2"])[6].value == 32.22
    assert (
        "90.000000"
        in cached.custom_doc_props["Базы процентов сотрудников (приведённые минуты)"].value
    )


def test_export_http_csrf_audit_and_hash(api_client, sign_in, time_data, admin_user):
    write(time_data[0], time_data[2])
    sign_in(api_client, admin_user)
    path = "/api/v1/reports/export-xlsx/"
    payload = {"month": business_today().replace(day=1).isoformat()}
    response = api_client.post(path, payload, format="json")
    assert response.status_code == 200, response.content[:1000]
    assert response["Content-Type"].endswith("spreadsheetml.sheet")
    assert "attachment;" in response["Content-Disposition"]
    assert "no-store" in response["Cache-Control"]
    assert sha256(response.content).hexdigest() == response["X-File-SHA256"]
    event = AuditLog.objects.get(action="report.xlsx_exported")
    assert event.object_id == response["X-Export-ID"]
    assert event.after["file_sha256"] == response["X-File-SHA256"]
    assert event.after["input_hash"] == response["X-Report-Hash"]
    with ZipFile(BytesIO(response.content)) as archive:
        assert not any("externalLinks" in name for name in archive.namelist())
        # The strict OpenXML package reader requires default namespace manifests.
        for manifest in ["[Content_Types].xml", "_rels/.rels", "xl/_rels/workbook.xml.rels"]:
            with parseString(archive.read(manifest)) as document:
                assert document.documentElement.prefix is None
    api_client.credentials()
    assert api_client.post(path, payload, format="json").status_code == 403
    assert AuditLog.objects.filter(action="report.xlsx_exported").count() == 1


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"month": "2026-11-02"},
        {"month": "2026-11-01", "page": 1},
        {"kind": "summary", "date_from": "2026-02-01", "date_to": "2026-01-01"},
        {"kind": "summary", "date_from": "2025-01-01", "date_to": "2026-01-02"},
    ],
)
def test_export_validation(api_client, admin_user, payload):
    api_client.force_authenticate(user=admin_user)
    assert (
        api_client.post("/api/v1/reports/export-xlsx/", payload, format="json").status_code == 400
    )


def test_summary_http_and_empty_export(api_client, admin_user, calculation_rule):
    api_client.force_authenticate(user=admin_user)
    response = api_client.get(
        "/api/v1/reports/summary/", {"date_from": "2026-11-01", "date_to": "2026-11-30"}
    )
    assert response.status_code == 200, response.content
    assert response.json()["totals"]["actual_minutes"] == 0
    cached, _ = workbook(admin_user)
    assert employee_total(cached["Приложение 2"]) == 0
    assert not Timesheet.objects.exists()


def test_official_template_geometry_fonts_colors_and_reference_actuals():
    from apps.reports.dataset import calendar_days
    from apps.reports.xlsx import TEMPLATE, ReportWorkbook

    assert (
        sha256(TEMPLATE.read_bytes()).hexdigest()
        == "c15bfe4bf0707dc103aaa9647a998adee4a4fedfca846a03c54f5e5c2cbb69db"
    )
    template = load_workbook(TEMPLATE)
    reference = load_workbook(TEMPLATE, data_only=True)["Приложение 1"]
    rows = []
    for index in range(7, 15):
        cells = [
            {"minutes": int(reference.cell(index, day + 6).value * 60)}
            if reference.cell(index, day + 6).value is not None
            else None
            for day in range(1, 32)
        ]
        rows.append(
            {
                "rate_code": "REGULAR" if index < 11 else "OVERTIME",
                "rate_type_name": "",
                "service_name": reference[f"D{index}"].value,
                "concessionaire_name": reference[f"E{index}"].value,
                "work_type_name": reference[f"F{index}"].value or "",
                "cells": cells,
                "total": {"minutes": sum(cell["minutes"] for cell in cells if cell)},
            }
        )
    minutes = sum(row["total"]["minutes"] for row in rows)
    book = ReportWorkbook(False)
    book.monthly(
        {
            "month": date(2025, 10, 1),
            "days": calendar_days(date(2025, 10, 1)),
            "total": {"minutes": minutes},
            "groups": [
                {
                    "employee_name": reference["A7"].value,
                    "position_name": reference["B7"].value,
                    "department_name": reference["A5"].value,
                    "rows": rows,
                    "total": {"minutes": minutes},
                }
            ],
        }
    )
    result = load_workbook(BytesIO(book.finish()))
    actual = result["Приложение 1"]
    expected = template["Приложение 1"]
    assert result.sheetnames == ["Приложение 1"]
    assert str(actual.merged_cells) == str(expected.merged_cells)
    assert actual.page_setup == expected.page_setup
    assert [
        (key, value.width, value.min, value.max) for key, value in actual.column_dimensions.items()
    ] == [
        (key, value.width, value.min, value.max)
        for key, value in expected.column_dimensions.items()
    ]
    for row in expected:
        for cell in row:
            other = actual[cell.coordinate]
            assert other.value == cell.value, cell.coordinate
            for attribute in ["font", "fill", "border", "alignment", "protection", "number_format"]:
                if attribute == "fill" and cell.column > 3 and 7 <= cell.row <= 14:
                    assert other.fill.fill_type is None, cell.coordinate
                    continue
                # openpyxl synthesizes merged borders in merge traversal order;
                # compare actual styles, not workbook-local border indices.
                assert copy(getattr(other, attribute)) == copy(getattr(cell, attribute)), (
                    cell.coordinate,
                    attribute,
                )
    assert minutes == 233 * 60  # The sample's mixed weighted total is not a calculation oracle.


def test_official_summary_geometry_styles_and_numeric_percentages():
    from apps.calculations.engine import MICRO
    from apps.reports.xlsx import TEMPLATE, ReportWorkbook

    reference = load_workbook(TEMPLATE)["Приложение 2"]
    book = ReportWorkbook(False)
    book.summary(
        {
            "date_from": date(2025, 10, 1),
            "date_to": date(2025, 10, 31),
            "employees": [
                {
                    "employee_name": reference["B24"].value,
                    "selected": {"weighted_units": 21 * 60 * MICRO},
                    "selected_percent": "100.00",
                    "rows": [
                        {
                            "position_name": reference["C24"].value,
                            "service_name": reference[f"D{index + 24}"].value,
                            "concessionaire_name": reference[f"E{index + 24}"].value,
                            "weighted_units": (index + 1) * 60 * MICRO,
                            "percent": str([10, 20, 15, 15, 20, 20][index]),
                        }
                        for index in range(6)
                    ],
                }
            ],
        }
    )
    exported = book.finish()
    result = load_workbook(BytesIO(exported))
    actual = result["Приложение 2"]
    assert result.sheetnames == ["Приложение 2"]
    assert str(actual.merged_cells) == str(reference.merged_cells)
    assert actual.page_setup == reference.page_setup
    assert actual.sheet_view.topLeftCell == "A19"
    assert all(actual.row_dimensions[index].hidden for index in range(1, 19))
    assert [(key, value.width) for key, value in actual.column_dimensions.items()] == [
        (key, value.width) for key, value in reference.column_dimensions.items()
    ]
    for row in reference.iter_rows(min_row=19, max_row=34):
        for cell in row:
            other = actual[cell.coordinate]
            for attribute in ["font", "fill", "border", "alignment", "protection"]:
                if (
                    attribute == "border"
                    and 23 <= cell.row <= 30
                    and cell.column_letter in "BCDEFG"
                ):
                    framed = other.border
                    assert [
                        framed.left.style,
                        framed.right.style,
                        framed.top.style,
                        framed.bottom.style,
                    ] == ["thin"] * 4, cell.coordinate
                    continue
                if attribute == "fill" and cell.column_letter in "DE" and 24 <= cell.row <= 29:
                    assert other.fill.fill_type is None, cell.coordinate
                    continue
                assert copy(getattr(other, attribute)) == copy(getattr(cell, attribute)), (
                    cell.coordinate,
                    attribute,
                )
            if cell.row == 23 or cell.coordinate in ["A19", "A21", "E30", "E33", "E34"]:
                assert other.value == cell.value
    cached = load_workbook(BytesIO(exported), data_only=True).active
    assert cached["F30"].value == 21 and cached["G30"].value == 100
    assert cached["G24"].number_format == "0.00"


@pytest.mark.parametrize(
    "month", [date(2026, 2, 1), date(2024, 2, 1), date(2026, 11, 1), date(2026, 5, 1)]
)
def test_template_keeps_total_column_and_moves_weekend_styles(month):
    from apps.reports.dataset import calendar_days
    from apps.reports.xlsx import ReportWorkbook, column

    days = calendar_days(month)
    book = ReportWorkbook(False)
    book.monthly(
        {
            "month": month,
            "days": days,
            "total": {"minutes": 61},
            "groups": [
                {
                    "employee_name": "Иванов Иван Иванович",
                    "position_name": "Инженер",
                    "department_name": "Отдел",
                    "total": {"minutes": 61},
                    "rows": [
                        {
                            "rate_code": "REGULAR",
                            "service_name": "Сервис",
                            "concessionaire_name": "Концедент",
                            "work_type_name": "Работы",
                            "cells": [None] * (len(days) - 1) + [{"minutes": 61}],
                            "total": {"minutes": 61},
                        }
                    ],
                }
            ],
        }
    )
    actual = load_workbook(BytesIO(book.finish()), data_only=True).active
    assert actual["AL15"].value == pytest.approx(61 / 60)
    for day in range(1, 32):
        address = column(day + 6)
        assert actual[f"{address}6"].value == (day if day <= len(days) else None)
        weekend = day <= len(days) and days[day - 1]["is_weekend"]
        assert actual[f"{address}7"].font.italic == weekend
        assert (actual[f"{address}6"].fill.fgColor.rgb == "FFFF9000") == weekend
        assert actual[f"{address}7"].value == (pytest.approx(61 / 60) if day == len(days) else None)


@pytest.mark.parametrize(
    "kind,names", [("monthly", ["Приложение 1"]), ("summary", ["Приложение 2"])]
)
def test_single_form_exports_have_no_sample_data_or_stale_links(time_data, admin_user, kind, names):
    write(time_data[0], time_data[2])
    query = (
        {"month": business_today().replace(day=1)}
        if kind == "monthly"
        else {"date_from": business_today().replace(day=1), "date_to": business_today()}
    )
    data, *_ = export_xlsx(actor=admin_user, kind=kind, **query)
    book = load_workbook(BytesIO(data))
    assert book.sheetnames == names
    with ZipFile(BytesIO(data)) as archive:
        assert "xl/calcChain.xml" not in archive.namelist()
        assert "xl/sharedStrings.xml" not in archive.namelist()
        assert not any("Шамрин".encode() in archive.read(name) for name in archive.namelist())
