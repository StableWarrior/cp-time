"""Explicit, idempotent local demo setup through the audited business services."""

import secrets
from datetime import timedelta
from uuid import NAMESPACE_URL, uuid5

from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.accounts.models import User
from apps.accounts.roles import Role
from apps.accounts.services import change_scopes, create_account
from apps.audit.models import AuditLog
from apps.audit.services import record
from apps.departments.models import Department
from apps.directories.models import Concessionaire, Position, RateType, Service, WorkType
from apps.directories.services import change_catalog
from apps.employees.models import Employee, NaturalPerson, WorkSchedule
from apps.employees.services import create_employee
from apps.time_entries.services import mutate_time
from apps.timesheets.models import ReportingPeriod, Timesheet
from apps.timesheets.services import create_period
from apps.timesheets.workflow import transition
from common.dates import business_today
from common.errors import Conflict
from common.mutations import begin_change

REASON = "Демонстрационные данные DEMO по явному запросу пользователя"
USERNAMES = [
    "demo.manager",
    "demo.accountant",
    "demo.employee",
    "demo.employee2",
    "demo.employee3",
    "demo.employee4",
]


@transaction.atomic
def seed_demo(*, actor, month):
    begin_change(actor, REASON)
    marker = f"DEMO_V1:{month.isoformat()}"
    previous = AuditLog.objects.filter(action="demo.seeded", object_id=marker).first()
    if previous:
        return {"created": False, **previous.after, "accounts": []}
    if month.day != 1 or month > business_today():
        raise ValidationError("Укажите первое число текущего или прошедшего месяца.")
    # Never reuse or modify an unrelated record with a reserved demo identifier.
    if (
        User.objects.filter(username__in=USERNAMES).exists()
        or Employee.objects.filter(personnel_number__startswith="DEMO-").exists()
    ):
        raise Conflict("Учётки или сотрудники DEMO уже существуют без маркера этого набора.")
    for model in [Department, Position, Service, Concessionaire, WorkType, WorkSchedule]:
        if model.objects.filter(code__startswith="DEMO-").exists():
            raise Conflict("Справочники DEMO уже существуют без маркера этого набора.")
    dates = [month + timedelta(days=i) for i in range(31)]
    dates = [day for day in dates if day.month == month.month and day <= business_today()]
    weekdays = [day for day in dates if day.weekday() < 5][:10]
    weekend = next((day for day in dates if day.weekday() >= 5 and day > month), None)
    if len(weekdays) < 10 or weekend is None:
        raise ValidationError("Для набора нужны десять прошедших рабочих дней и один выходной.")
    period = ReportingPeriod.objects.filter(month=month).first()
    if period and period.status != ReportingPeriod.Status.OPEN:
        raise Conflict("Демонстрационные записи добавляются только в открытый период.")
    if period is None:
        period = create_period(actor=actor, month=month, reason=REASON)

    def catalog(model, code, name, **extra):
        return change_catalog(
            actor=actor, model=model, values={"code": code, "name": name, **extra}, reason=REASON
        )

    departments = [
        catalog(Department, "DEMO-DEV", "DEMO · Разработка"),
        catalog(Department, "DEMO-OPS", "DEMO · Эксплуатация"),
    ]
    position = catalog(Position, "DEMO-ENGINEER", "Инженер (DEMO)")
    schedule = catalog(
        WorkSchedule,
        "DEMO-5X2",
        "DEMO · 5/2, 8 часов",
        daily_norm_minutes=480,
        timezone="Asia/Vladivostok",
    )
    services = [
        catalog(Service, f"DEMO-S{i + 1}", name)
        for i, name in enumerate(
            [
                "DEMO · Портал цифровых услуг",
                "DEMO · Региональная инфраструктура",
                "DEMO · Система обращений",
            ]
        )
    ]
    concessionaires = [
        catalog(Concessionaire, "DEMO-C1", "DEMO · Регион"),
        catalog(Concessionaire, "DEMO-C2", "DEMO · Муниципалитет"),
    ]
    work_types = [
        catalog(WorkType, f"DEMO-W{i + 1}", name)
        for i, name in enumerate(
            [
                "DEMO · Разработка",
                "DEMO · Поддержка",
                "DEMO · Аналитика",
            ]
        )
    ]
    accounts = []

    def account(username, role):
        password = f"CpT-{secrets.token_urlsafe(16)}!"
        user = create_account(
            actor=actor,
            username=username,
            email=f"{username}@example.invalid",
            password=password,
            roles=[role],
            reason=REASON,
        )
        accounts.append({"username": username, "password": password, "role": role})
        user.refresh_from_db()
        return user

    manager = account(USERNAMES[0], Role.MANAGER)
    account(USERNAMES[1], Role.ACCOUNTANT)
    manager = change_scopes(
        actor=actor,
        account_id=manager.pk,
        expected_revision=manager.session_version,
        reason=REASON,
        scopes=[
            {"department_id": department, "include_descendants": False}
            for department in departments
        ],
    )
    rates = {
        row.code: row.pk
        for row in RateType.objects.filter(
            code__in=["REGULAR", "OVERTIME", "WEEKEND_HOLIDAY"], is_active=True
        )
    }
    if len(rates) != 3:
        raise Conflict("Нужны активные системные тарифы REGULAR, OVERTIME, WEEKEND_HOLIDAY.")
    employees, sheets, entry_count = [], [], 0
    for index, (last_name, first_name, target_status) in enumerate(
        [
            ("Демонстрационный", "Алексей", "DRAFT"),
            ("Примерова", "Мария", "PENDING_APPROVAL"),
            ("Тестовый", "Иван", "RETURNED"),
            ("Образцова", "Анна", "APPROVED"),
        ]
    ):
        user = account(USERNAMES[index + 2], Role.EMPLOYEE)
        person = change_catalog(
            actor=actor,
            model=NaturalPerson,
            values={"last_name": last_name, "first_name": first_name, "middle_name": "DEMO"},
            reason=REASON,
        )
        employee = create_employee(
            actor=actor,
            values={
                "person_id": person.pk,
                "user_id": user.pk,
                "personnel_number": f"DEMO-{index + 1:03}",
                "start_date": month,
                "department_id": departments[index // 2].pk,
                "position_id": position.pk,
                "schedule_id": schedule.pk,
                "notes": "Синтетические демонстрационные данные",
            },
            reason=REASON,
        )
        user.refresh_from_db()
        entries = []

        def entry(
            day,
            minutes,
            rate,
            project,
            work,
            *,
            rows=entries,
            concessionaire_id=concessionaires[index % 2].pk,
        ):
            rows.append(
                {
                    "work_date": day,
                    "duration_minutes": minutes,
                    "rate_type_id": rates[rate],
                    "service_id": services[project % len(services)].pk,
                    "concessionaire_id": concessionaire_id,
                    "work_type_id": work_types[work % len(work_types)].pk,
                    "comment": "DEMO · Пример учёта рабочего времени",
                }
            )

        for day in weekdays:
            entry(day, 300, "REGULAR", index, 0)
            entry(day, 180, "REGULAR", index + 1, 1)
        for day in [weekdays[2], weekdays[7]]:
            entry(day, 60, "OVERTIME", index, 0)
            entry(day, 90, "OVERTIME", index + 1, 2)
        entry(weekend, 120, "WEEKEND_HOLIDAY", index + 2, 1)
        result = mutate_time(
            actor=user,
            route="demo-v1",
            key=uuid5(NAMESPACE_URL, f"{marker}:{employee.pk}"),
            payload={"create": entries, "reason": REASON},
        )
        entry_count += len(result["entries"])
        sheet = Timesheet.objects.get(pk=result["entries"][0]["timesheet_id"])

        def move(who, action, **extra):
            nonlocal sheet
            sheet = transition(
                actor=who,
                requests=[{"id": sheet.pk, "expected_revision": sheet.revision}],
                action=action,
                reason="DEMO · Уточните описание сверхурочной работы"
                if action == "RETURNED"
                else REASON,
                **extra,
            )[0]

        move(actor, "ASSIGNED", approver_id=manager.pk)
        if target_status != "DRAFT":
            move(user, "SUBMITTED")
        if target_status in {"RETURNED", "APPROVED"}:
            move(manager, target_status)
        employees.append(employee.pk)
        sheets.append({"id": sheet.pk, "number": employee.personnel_number, "status": sheet.status})
    result = {
        "month": month.isoformat(),
        "employee_ids": employees,
        "timesheets": sheets,
        "entries": entry_count,
        "department_ids": [item.pk for item in departments],
        "usernames": USERNAMES,
        "rule_status": period.calculation_rule.status,
    }
    record(
        actor=actor,
        action="demo.seeded",
        object_type="reports.DemoData",
        object_id=marker,
        before={},
        after=result,
        reason=REASON,
    )
    return {"created": True, **result, "accounts": accounts}
