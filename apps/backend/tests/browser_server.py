"""Real HTTP API for browser tests. Only a new, isolated PostgreSQL database is used."""

import os
import signal
import uuid
from datetime import date
from wsgiref.simple_server import WSGIRequestHandler, make_server

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")


def main():
    import django

    django.setup()
    from django.conf import settings
    from django.contrib.auth.models import Group
    from django.core.wsgi import get_wsgi_application
    from django.db import connection, connections
    from django.test.utils import setup_databases, teardown_databases

    from apps.accounts.models import User
    from apps.accounts.roles import Role
    from apps.departments.models import Department, ManagerScope
    from apps.directories.models import Position
    from apps.employees.models import (
        Employee,
        EmployeeAssignmentHistory,
        NaturalPerson,
        WorkSchedule,
    )
    from apps.timesheets.models import ReportingPeriod, Timesheet

    if os.environ.get("CP_TIME_BROWSER_TEST") != "1":
        raise SystemExit("Explicit browser test mode is required")
    target = f"cp_time_browser_{uuid.uuid4().hex}"
    settings.DATABASES["default"]["TEST"]["NAME"] = target
    connection.settings_dict["TEST"]["NAME"] = target
    old_config = setup_databases(verbosity=0, interactive=False)
    try:
        if connection.settings_dict["NAME"] != target:
            raise RuntimeError("Refusing to seed a non-test database")
        password = "CpTime-browser-test-only-7!passphrase"
        users = {}
        for role in Role.values:
            user = User.objects.create_user(username=f"e2e_{role.lower()}", password=password)
            user.groups.add(Group.objects.get(name=role))
            users[role] = user
        department = Department.objects.create(code="e2e", name="Разработка информационных систем")
        foreign = Department.objects.create(code="foreign", name="Другое подразделение")
        position = Position.objects.create(code="e2e-engineer", name="Инженер")
        schedule = WorkSchedule.objects.create(code="e2e-480", name="Рабочий день 8 часов")
        ManagerScope.objects.create(manager=users[Role.MANAGER], department=department)
        period = ReportingPeriod.objects.create(month=date(2026, 11, 1))
        employees = []
        for index in range(25):
            person = NaturalPerson.objects.create(
                first_name="Александр" if index == 0 else "Тест",
                last_name="Демонстрационный-Длинноеимядляпроверки"
                if index == 0
                else f"Сотрудник{index:02}",
            )
            employee = Employee.objects.create(
                person=person,
                user=users[Role.EMPLOYEE] if index == 0 else None,
                personnel_number=f"E2E-{index:03}",
                start_date=date(2024 if index == 23 else 2026, 1, 1),
            )
            EmployeeAssignmentHistory.objects.create(
                employee=employee,
                department=foreign if index == 24 else department,
                position=position,
                schedule=schedule,
                valid_from=date(2024 if index == 23 else 2026, 1, 1),
            )
            Timesheet.objects.create(employee=employee, period=period)
            employees.append(employee)
        seed_employee_scenarios(users, employees, period)
        connections.close_all()

        class QuietHandler(WSGIRequestHandler):
            def log_message(self, format, *args):
                pass

        def stop(signum, frame):
            raise KeyboardInterrupt

        signal.signal(signal.SIGTERM, stop)
        with make_server(
            "0.0.0.0", 8000, get_wsgi_application(), handler_class=QuietHandler
        ) as server:
            print("Isolated browser API ready on :8000", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
    finally:
        connections.close_all()
        teardown_databases(old_config, verbosity=0)
        print("Isolated browser database removed", flush=True)


def seed_employee_scenarios(users, employees, november):
    """Exercise real services, including approval evidence and an immutable closure."""
    from apps.accounts.models import User
    from apps.accounts.roles import Role
    from apps.calculations.selectors import default_rule
    from apps.calculations.services import approve_rule, create_rule
    from apps.directories.models import Concessionaire, RateType, Service, WorkType
    from apps.time_entries.services import mutate_time
    from apps.timesheets.models import ReportingPeriod, Timesheet
    from apps.timesheets.workflow import close_period, transition

    admin = users[Role.ADMIN]
    worker = users[Role.EMPLOYEE]
    manager = users[Role.MANAGER]
    service = Service.objects.create(
        code="a-portal", name="Портал цифровых услуг и межведомственного взаимодействия"
    )
    for index in range(24):
        Service.objects.create(code=f"b-project-{index:02}", name=f"Сервис для поиска {index:02}")
    concessionaire = Concessionaire.objects.create(code="e2e", name="Приморский край")
    work_type = WorkType.objects.create(code="e2e", name="Разработка")
    rate = RateType.objects.get(code=RateType.Code.REGULAR)
    november.calculation_rule = default_rule()
    november.save(update_fields=["calculation_rule"])

    def write(actor, work_date, minutes=120, **overrides):
        return mutate_time(
            actor=actor,
            route="browser-fixture",
            key=uuid.uuid4(),
            payload={
                "create": [
                    {
                        "work_date": work_date,
                        "service_id": service.pk,
                        "concessionaire_id": concessionaire.pk,
                        "work_type_id": work_type.pk,
                        "rate_type_id": rate.pk,
                        "duration_minutes": minutes,
                        "comment": "Тестовая запись: проверка интерфейса на отдельной базе.",
                        **overrides,
                    }
                ]
            },
        )

    def move(actor, sheet, action, **extra):
        sheet.refresh_from_db()
        return transition(
            actor=actor,
            requests=[{"id": sheet.pk, "expected_revision": sheet.revision}],
            action=action,
            reason="Проверка интерфейса в изолированной базе",
            **extra,
        )[0]

    write(worker, date(2026, 11, 5))
    sheet = Timesheet.objects.get(employee=employees[0], period=november)
    move(admin, sheet, "ASSIGNED", approver_id=manager.pk)
    for month, status in [(9, "APPROVED"), (10, "RETURNED")]:
        period = ReportingPeriod.objects.create(
            month=date(2026, month, 1), calculation_rule=default_rule()
        )
        write(worker, date(2026, month, 5))
        sheet = Timesheet.objects.get(employee=employees[0], period=period)
        move(admin, sheet, "ASSIGNED", approver_id=manager.pk)
        move(worker, sheet, "SUBMITTED")
        move(manager, sheet, status)

    rule = create_rule(actor=admin, version="BROWSER_CLOSURE_ONLY", reason="Только тестовая БД")
    approve_rule(
        actor=admin, pk=rule.pk, expected_config_hash=rule.config_hash, reason="Только тестовая БД"
    )
    august = ReportingPeriod.objects.create(month=date(2026, 8, 1), calculation_rule=rule)
    for employee in employees:
        owner = employee.user
        if owner is None:
            owner = User.objects.create(username=f"fixture_owner_{employee.pk}")
            owner.set_unusable_password()
            owner.save(update_fields=["password"])
            owner.groups.add(worker.groups.get(name=Role.EMPLOYEE))
            employee.user = owner
            employee.save(update_fields=["user"])
        write(owner, date(2026, 8, 5))
        sheet = Timesheet.objects.get(employee=employee, period=august)
        move(admin, sheet, "ASSIGNED", approver_id=admin.pk)
        move(owner, sheet, "SUBMITTED")
        move(admin, sheet, "APPROVED")
    august.refresh_from_db()
    close_period(
        actor=users[Role.ACCOUNTANT],
        pk=august.pk,
        expected_revision=august.revision,
        reason="Только тестовая БД",
    )

    # Pending November sheets for manager queue, detail pagination and atomic decisions.
    # Index 1 stays an untouched draft; index 24 remains outside the manager's scope.
    for index in range(2, 25):
        employee = employees[index]
        for _ in range(23 if index == 2 else 1):
            write(employee.user, date(2026, 11, 6), minutes=20)
        if index == 23:
            write(
                employee.user,
                date(2026, 11, 6),
                minutes=30,
                rate_type_id=RateType.objects.get(code=RateType.Code.OVERTIME).pk,
            )
        sheet = Timesheet.objects.get(employee=employee, period=november)
        approver = admin if index == 24 else manager
        move(admin, sheet, "ASSIGNED", approver_id=approver.pk)
        move(employee.user, sheet, "SUBMITTED")

    ReportingPeriod.objects.create(month=date(2024, 2, 1), calculation_rule=default_rule())
    write(employees[23].user, date(2024, 2, 29), minutes=61)
    write(employees[23].user, date(2024, 2, 29), minutes=29)
    february_sheet = Timesheet.objects.get(employee=employees[23], period__month=date(2024, 2, 1))
    move(admin, february_sheet, "ASSIGNED", approver_id=manager.pk)
    move(employees[23].user, february_sheet, "SUBMITTED")
    move(manager, february_sheet, "APPROVED")


if __name__ == "__main__":
    main()
