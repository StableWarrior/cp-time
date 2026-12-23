from datetime import date, timedelta

from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.accounts.models import User
from apps.accounts.signals import revoke_user_sessions
from apps.audit.services import record
from apps.departments.models import Department
from apps.directories.models import Position
from common.dates import business_today
from common.errors import Conflict
from common.mutations import begin_change, locked, snapshot

from .models import Employee, EmployeeAssignmentHistory, NaturalPerson, WorkSchedule

EMPLOYEE_FIELDS = ["person_id", "user_id", "personnel_number", "start_date", "end_date", "notes"]
ASSIGNMENT_FIELDS = [
    "department_id",
    "position_id",
    "schedule_id",
    "valid_from",
    "valid_to",
    "department_name_snapshot",
    "position_name_snapshot",
]


def employee_snapshot(employee):
    result = snapshot(employee, EMPLOYEE_FIELDS)
    result["assignments"] = [
        {
            key: value.isoformat() if hasattr(value, "isoformat") else value
            for key, value in row.items()
        }
        for row in employee.assignments.values("id", *ASSIGNMENT_FIELDS)
    ]
    return result


def active_reference(model, pk, field, *, nullable=False):
    if pk is None and nullable:
        return None
    obj = model.objects.filter(pk=pk, is_active=True).first()
    if obj is None:
        raise ValidationError({field: ["Выберите существующую активную запись."]})
    return obj


def link_user(employee, user_id):
    user = active_reference(User, user_id, "user_id", nullable=True)
    if user and Employee.objects.filter(user=user).exclude(pk=employee.pk).exists():
        raise ValidationError({"user_id": ["Аккаунт уже связан с сотрудником."]})
    previous = employee.user_id
    employee.user = user
    if previous != user_id:
        revoke_user_sessions([pk for pk in [previous, user_id] if pk is not None])


def new_assignment(employee, *, department_id, position_id, valid_from, schedule_id=None):
    department = active_reference(Department, department_id, "department_id")
    position = active_reference(Position, position_id, "position_id")
    schedule = active_reference(WorkSchedule, schedule_id, "schedule_id", nullable=True)
    assignment = EmployeeAssignmentHistory(
        employee=employee,
        department=department,
        position=position,
        schedule=schedule,
        valid_from=valid_from,
        valid_to=employment_end(employee),
        department_name_snapshot=department.name,
        position_name_snapshot=position.name,
    )
    assignment.full_clean()
    assignment.save()


def employment_end(employee):
    if employee.end_date == date.max:
        raise ValidationError({"end_date": ["Дата окончания слишком велика."]})
    return employee.end_date + timedelta(days=1) if employee.end_date else None


def protect_closed_employment(start_date, end_date):
    from apps.timesheets.models import ReportingPeriod

    periods = ReportingPeriod.objects.filter(
        status=ReportingPeriod.Status.CLOSED, month__gte=start_date.replace(day=1)
    )
    if end_date:
        periods = periods.filter(month__lte=end_date.replace(day=1))
    if periods.exists():
        raise Conflict(
            "Кадровые даты затрагивают закрытый месяц. Сначала повторно откройте период.",
            code="closed_employment_period",
        )


def finish(employee, *, actor, before, reason, action, correlation_id):
    record(
        actor=actor,
        action=f"employee.{action}",
        object_type=employee._meta.label,
        object_id=employee.pk,
        before=before,
        after=employee_snapshot(employee),
        reason=reason,
        correlation_id=correlation_id,
    )
    return employee


@transaction.atomic
def onboard_employee(*, actor, values, reason, correlation_id=None):
    from apps.accounts.roles import Role
    from apps.accounts.services import create_account
    from apps.directories.services import change_catalog

    begin_change(actor, reason)
    data = dict(values)
    person = data.pop("person", None)
    account = data.pop("account", None)
    if person is not None:
        data["person_id"] = change_catalog(
            actor=actor,
            model=NaturalPerson,
            values=person,
            reason=reason,
            action="created",
            correlation_id=correlation_id,
        ).pk
    if account is not None:
        data["user_id"] = create_account(
            actor=actor,
            roles=[Role.EMPLOYEE],
            reason=reason,
            correlation_id=correlation_id,
            **account,
        ).pk
    return create_employee(actor=actor, values=data, reason=reason, correlation_id=correlation_id)


@transaction.atomic
def create_employee(*, actor, values, reason, correlation_id=None):
    begin_change(actor, reason)
    data = dict(values)
    assignment = {key: data.pop(key) for key in ["department_id", "position_id"]}
    assignment["schedule_id"] = data.pop("schedule_id", None)
    person = active_reference(NaturalPerson, data.pop("person_id"), "person_id")
    user_id = data.pop("user_id", None)
    employee = Employee(person=person, **data)
    # Временно закоментировал - чтобы можно было создать сотрудника задним числом
    # protect_closed_employment(employee.start_date, employee.end_date)
    link_user(employee, user_id)
    employee.full_clean()
    employee.save()
    new_assignment(employee, **assignment, valid_from=employee.start_date)
    return finish(
        employee,
        actor=actor,
        before={},
        reason=reason,
        action="created",
        correlation_id=correlation_id,
    )


@transaction.atomic
def change_employee(*, actor, pk, expected_revision, reason, action, values, correlation_id=None):
    begin_change(actor, reason)
    employee = locked(Employee, pk, expected_revision)
    before = employee_snapshot(employee)
    if action == "restored":
        if employee.is_active:
            raise Conflict("Сотрудник уже активен.", code="invalid_state")
        active_reference(NaturalPerson, employee.person_id, "person_id")
        for assignment in employee.assignments.filter(
            valid_to__isnull=True
        ) | employee.assignments.filter(valid_to__gt=business_today()):
            active_reference(Department, assignment.department_id, "department_id")
            active_reference(Position, assignment.position_id, "position_id")
            active_reference(WorkSchedule, assignment.schedule_id, "schedule_id", nullable=True)
        employee.is_active = True
    else:
        if not employee.is_active:
            raise Conflict("Сначала восстановите сотрудника из архива.", code="archived")
        if action == "archived":
            employee.is_active = False
            if employee.user_id:
                revoke_user_sessions([employee.user_id])
        elif action == "user_changed":
            link_user(employee, values["user_id"])
        elif action == "transferred":
            from apps.time_entries.models import TimeEntry

            effective = values["effective_from"]
            if TimeEntry.objects.filter(
                day__employee=employee, day__work_date__gte=effective
            ).exists():
                raise Conflict(
                    "За затрагиваемые даты уже есть записи времени. Требуется коррекция.",
                    code="assignment_in_use",
                )
            previous = employee.assignments.order_by("-valid_from").first()
            if effective < business_today() or effective < employee.start_date:
                raise ValidationError(
                    {
                        "effective_from": [
                            "Перевод возможен начиная с сегодняшнего дня и даты найма."
                        ]
                    }
                )
            if previous and effective <= previous.valid_from:
                raise ValidationError(
                    {"effective_from": ["Дата должна следовать за последним назначением."]}
                )
            if employee.end_date and effective > employee.end_date:
                raise ValidationError(
                    {"effective_from": ["Дата находится после окончания работы."]}
                )
            if previous:
                previous.valid_to = effective
                previous.full_clean()
                previous.save(update_fields=["valid_to"])
            new_assignment(
                employee,
                department_id=values["department_id"],
                position_id=values["position_id"],
                schedule_id=values.get("schedule_id"),
                valid_from=effective,
            )
            if employee.user_id:
                revoke_user_sessions([employee.user_id])
        elif action == "updated":
            if not values or set(values) - {"personnel_number", "end_date", "notes"}:
                raise ValidationError("Укажите допустимые изменяемые поля.")
            if "end_date" in values and values["end_date"] != employee.end_date:
                if values["end_date"] == date.max:
                    raise ValidationError({"end_date": ["Дата окончания слишком велика."]})
                old_end, new_end = employee.end_date or date.max, values["end_date"] or date.max
                first_changed = min(old_end, new_end) + timedelta(days=1)
                last_changed = max(old_end, new_end)
                protect_closed_employment(
                    first_changed, None if last_changed == date.max else last_changed
                )
                from apps.timesheets.models import Timesheet

                if (
                    values["end_date"]
                    and Timesheet.objects.filter(
                        employee=employee, period__month__gt=values["end_date"].replace(day=1)
                    ).exists()
                ):
                    raise Conflict(
                        "После новой даты увольнения есть подготовленные табели. "
                        "Требуется сверка состава.",
                        code="employee_timesheets_exist",
                    )
            for key, value in values.items():
                setattr(employee, key, value)
            if "end_date" in values:
                from apps.time_entries.models import TimeEntry

                if (
                    employee.end_date
                    and TimeEntry.objects.filter(
                        day__employee=employee, day__work_date__gt=employee.end_date
                    ).exists()
                ):
                    raise Conflict(
                        "Есть записи времени после даты окончания работы.", code="employee_in_use"
                    )
                last = employee.assignments.order_by("-valid_from").first()
                if last:
                    if employee.end_date and last.valid_from > employee.end_date:
                        raise ValidationError({"end_date": ["Есть назначение после этой даты."]})
                    last.valid_to = employment_end(employee)
                    last.full_clean()
                    last.save(update_fields=["valid_to"])
        else:
            raise ValueError("Unsupported employee action")
    employee.full_clean()
    employee.revision += 1
    employee.save()
    return finish(
        employee,
        actor=actor,
        before=before,
        reason=reason,
        action=action,
        correlation_id=correlation_id,
    )
