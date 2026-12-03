from datetime import date, timedelta

import pytest
from django.contrib.auth.models import Group
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.roles import Role
from apps.departments.models import Department
from apps.directories.models import Concessionaire, Position, RateType, Service, WorkType
from apps.employees.models import Employee, EmployeeAssignmentHistory, NaturalPerson, WorkSchedule
from apps.time_entries.models import TimeEntryPolicy
from apps.timesheets.models import ReportingPeriod
from common.dates import business_today

TEST_PASSWORD = "CpTime-test-only-7!long-passphrase"


@pytest.fixture
def calculation_rule(db):
    from apps.calculations.engine import DEFAULT_RULE_VERSION
    from apps.calculations.models import CalculationRuleVersion, content_hash

    rule = CalculationRuleVersion(version=DEFAULT_RULE_VERSION)
    rule.config_hash = content_hash(rule.config())
    return CalculationRuleVersion.objects.get_or_create(
        version=rule.version, defaults={"config_hash": rule.config_hash}
    )[0]


@pytest.fixture
def user_factory(db):
    def create(username, *roles, **extra):
        user = User.objects.create_user(username=username, password=TEST_PASSWORD, **extra)
        user.groups.set([Group.objects.get_or_create(name=role)[0] for role in roles])
        user.refresh_from_db()
        return user

    return create


@pytest.fixture
def admin_user(user_factory):
    return user_factory("admin", Role.ADMIN)


@pytest.fixture
def api_client():
    return APIClient(enforce_csrf_checks=True)


@pytest.fixture
def sign_in():
    def authenticate(client, user, password=TEST_PASSWORD):
        csrf = client.get("/api/v1/auth/csrf/")
        assert csrf.status_code == 200
        result = client.post(
            "/api/v1/auth/login/",
            {"username": user.username, "password": password},
            format="json",
            HTTP_X_CSRFTOKEN=csrf.json()["csrf_token"],
        )
        assert result.status_code == 200, result.content
        client.credentials(HTTP_X_CSRFTOKEN=result.json()["csrf_token"])
        return result

    return authenticate


@pytest.fixture
def employee_factory(db):
    position = Position.objects.create(code="engineer", name="Инженер")

    def create(user, department, number=None):
        person = NaturalPerson.objects.create(first_name="Тест", last_name=user.username)
        employee = Employee.objects.create(
            user=user,
            person=person,
            personnel_number=number or str(user.pk),
            start_date=date(2025, 1, 1),
        )
        EmployeeAssignmentHistory.objects.create(
            employee=employee, department=department, position=position, valid_from=date(2025, 1, 1)
        )
        return employee

    return create


@pytest.fixture
def departments(db):
    return Department.objects.create(code="A", name="Отдел А"), Department.objects.create(
        code="B", name="Отдел Б"
    )


@pytest.fixture
def time_data(user_factory, employee_factory, departments, calculation_rule):
    user = user_factory("time-worker", Role.EMPLOYEE)
    employee = employee_factory(user, departments[0])
    schedule = WorkSchedule.objects.create(code="standard", name="Норма", daily_norm_minutes=480)
    assignment = employee.assignments.get()
    assignment.schedule = schedule
    assignment.save()
    today = business_today()
    previous_month = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
    for month in [today.replace(day=1), previous_month]:
        ReportingPeriod.objects.get_or_create(
            month=month, defaults={"calculation_rule": calculation_rule}
        )
    TimeEntryPolicy.objects.get_or_create(pk=1)
    service = Service.objects.create(code="S", name="Сервис")
    concessionaire = Concessionaire.objects.create(code="C", name="Концедент")
    work_type = WorkType.objects.create(code="DEV", name="Разработка")
    rate, _ = RateType.objects.get_or_create(code="REGULAR", defaults={"name": "Норма"})
    payload = {
        "work_date": today.isoformat(),
        "service_id": service.pk,
        "concessionaire_id": concessionaire.pk,
        "work_type_id": work_type.pk,
        "rate_type_id": rate.pk,
        "duration_minutes": 60,
        "comment": "Работа",
    }
    return user, employee, payload
