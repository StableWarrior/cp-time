from datetime import date
from uuid import uuid4

import pytest
from rest_framework.exceptions import PermissionDenied

from apps.accounts.roles import Role
from apps.audit.models import AuditLog
from apps.calculations.models import CalculationRuleVersion
from apps.directories.models import Service
from apps.employees.models import Employee
from apps.reports.demo import seed_demo
from apps.reports.summary import summary_report
from apps.time_entries.models import TimeEntry
from apps.time_entries.services import mutate_time
from common.errors import Conflict

pytestmark = pytest.mark.django_db


def test_demo_real_workflow_totals_and_idempotency(admin_user, calculation_rule):
    month = date(2026, 11, 1)
    result = seed_demo(actor=admin_user, month=month)
    assert result["created"] and result["entries"] == 100
    assert {sheet["status"] for sheet in result["timesheets"]} == {
        "DRAFT",
        "PENDING_APPROVAL",
        "RETURNED",
        "APPROVED",
    }
    assert CalculationRuleVersion.objects.get(pk=calculation_rule.pk).status == "DRAFT"
    employee = Employee.objects.get(personnel_number="DEMO-001")
    before = employee.user.password
    entry = TimeEntry.objects.filter(day__employee=employee).first()
    mutate_time(
        actor=employee.user,
        route="demo-user-edit",
        key=uuid4(),
        payload={
            "update": [
                {"id": entry.pk, "expected_revision": entry.revision, "comment": "Моя правка"}
            ]
        },
    )
    count = AuditLog.objects.count()
    assert not seed_demo(actor=admin_user, month=month)["created"]
    assert AuditLog.objects.count() == count
    entry.refresh_from_db()
    employee.user.refresh_from_db()
    assert entry.comment == "Моя правка" and employee.user.password == before
    report = summary_report(
        actor=admin_user, date_from=month, date_to=date(2026, 11, 30), search="DEMO-"
    )
    assert report["totals"]["actual_minutes"] == 348 * 60
    assert report["totals"]["weighted_hours"] == "368.000000"
    assert "password" not in str(AuditLog.objects.filter(action="demo.seeded").get().after)


def test_demo_collision_rolls_back_and_requires_admin(admin_user, calculation_rule, user_factory):
    Service.objects.create(code="DEMO-existing", name="Existing")
    with pytest.raises(Conflict):
        seed_demo(actor=admin_user, month=date(2026, 11, 1))
    assert not Employee.objects.exists()
    with pytest.raises(PermissionDenied):
        seed_demo(actor=user_factory("not-admin", Role.EMPLOYEE), month=date(2026, 11, 1))
    assert not AuditLog.objects.filter(action="demo.seeded").exists()
