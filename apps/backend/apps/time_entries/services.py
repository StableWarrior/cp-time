import hashlib
import json
from uuid import UUID

from django.db import connection, transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.accounts.models import User
from apps.accounts.roles import roles_for
from apps.audit.services import record
from apps.directories.models import Concessionaire, RateType, Service, WorkType
from apps.timesheets.models import ReportingPeriod, Timesheet
from common.dates import business_today
from common.errors import Conflict, PreconditionRequired
from common.mutations import begin_change, locked

from .models import EmployeeDay, IdempotencyRequest, TimeEntry, TimeEntryPolicy, TimeEntryRevision
from .selectors import authorize_date, day_summary, target_employee, visible_entries
from .serializers import EntrySerializer, PolicySerializer

DATA_FIELDS = [
    "work_date",
    "service_id",
    "concessionaire_id",
    "work_type_id",
    "rate_type_id",
    "duration_minutes",
    "comment",
]


def shared_security(actor):
    # Block role/HR/catalog changes during a write, while allowing concurrent time requests.
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock_shared(hashtext('cp-time:account-security'))")
    current = User.objects.get(pk=actor.pk)
    if not roles_for(current) or current.session_version != actor.session_version:
        raise PermissionDenied("Сессия изменилась. Войдите заново.")
    return current


def idempotency_key(value):
    if not value:
        raise PreconditionRequired(
            "Укажите заголовок Idempotency-Key.", code="idempotency_key_required"
        )
    try:
        return UUID(str(value))
    except ValueError as exc:
        raise ValidationError({"Idempotency-Key": ["Ожидается UUID."]}) from exc


def lock_periods(dates, write_dates):
    months = {day.replace(day=1) for day in dates}
    periods = list(
        ReportingPeriod.objects.select_for_update().filter(month__in=months).order_by("month")
    )
    if len(periods) != len(months):
        raise ValidationError({"work_date": ["Период ещё не открыт администратором."]})
    write_months = {day.replace(day=1) for day in write_dates}
    if any(p.status != ReportingPeriod.Status.OPEN for p in periods if p.month in write_months):
        raise Conflict("Период закрыт для изменений.", code="period_closed")
    return {period.month: period for period in periods}


def lock_sheets(employee, periods, write_dates):
    period_ids = {periods[day.replace(day=1)].pk for day in write_dates}
    for pk in sorted(period_ids):
        Timesheet.objects.get_or_create(employee=employee, period_id=pk)
    sheets = list(
        Timesheet.objects.select_for_update()
        .filter(employee=employee, period_id__in=period_ids)
        .order_by("pk")
    )
    if any(
        sheet.status not in {Timesheet.Status.DRAFT, Timesheet.Status.RETURNED} for sheet in sheets
    ):
        raise Conflict("Табель недоступен для редактирования.", code="timesheet_locked")
    return {sheet.period_id: sheet for sheet in sheets}


def lock_days(employee, dates):
    for work_date in sorted(dates):
        EmployeeDay.objects.get_or_create(employee=employee, work_date=work_date)
    return {
        day.work_date: day
        for day in EmployeeDay.objects.select_for_update()
        .filter(employee=employee, work_date__in=dates)
        .order_by("work_date")
    }


def update_entry_data(entry, data, *, employee, actor, days, periods, sheets, policy, new):
    old_date = entry.day.work_date if not new else None
    work_date = data.get("work_date", old_date)
    assignment = authorize_date(actor, employee, work_date, write=True)
    if work_date > business_today():
        raise ValidationError({"work_date": ["Будущие фактические трудозатраты запрещены."]})
    refresh_labels = new or work_date != old_date
    labels = {} if refresh_labels else dict(entry.labels)
    if refresh_labels:
        labels.update(
            employee_name=employee.person.full_name,
            personnel_number=employee.personnel_number,
            department_name=assignment.department_name_snapshot or assignment.department.name,
            position_name=assignment.position_name_snapshot or assignment.position.name,
            norm_minutes=assignment.schedule.daily_norm_minutes if assignment.schedule else None,
        )
    for name, model, nullable in [
        ("service", Service, policy.allow_unallocated_service),
        ("concessionaire", Concessionaire, policy.allow_unallocated_concessionaire),
        ("work_type", WorkType, False),
        ("rate_type", RateType, False),
    ]:
        key = f"{name}_id"
        old_id = getattr(entry, key, None)
        pk = data.get(key, old_id)
        changed = refresh_labels or pk != old_id
        if pk is None:
            if not nullable and (new or key in data or refresh_labels):
                raise ValidationError({key: ["Значение обязательно по текущим настройкам."]})
            obj = None
        else:
            obj = model.objects.filter(pk=pk).first()
            if obj is None or (changed and not obj.is_active):
                raise ValidationError({key: ["Выберите активную запись справочника."]})
        setattr(entry, name, obj)
        if changed:
            labels[f"{name}_name"] = obj.name if obj else "Не распределено"
            if name == "rate_type":
                labels["rate_type_code"] = obj.code
    entry.labels = labels
    entry.day = days[work_date]
    entry.timesheet = sheets[periods[work_date.replace(day=1)].pk]
    entry.assignment = assignment
    for key in ["duration_minutes", "comment"]:
        if key in data:
            setattr(entry, key, data[key])
    entry.updated_by = actor
    if type(entry.duration_minutes) is not int:
        raise ValidationError({"duration_minutes": ["Укажите целое число минут."]})
    entry.full_clean()


def save_entry(entry, *, actor, before, reason, correlation_id, action):
    entry.save()
    after = dict(EntrySerializer(entry).data)
    TimeEntryRevision.objects.create(
        entry=entry, revision=entry.revision, actor=actor, payload=after
    )
    record(
        actor=actor,
        action=f"time_entry.{action}",
        object_type="time_entries.TimeEntry",
        object_id=entry.pk,
        before=before,
        after=after,
        reason=reason,
        correlation_id=correlation_id,
    )
    return after


@transaction.atomic
def mutate_time(
    *, actor, route, key, payload, employee_id=None, copy_day=False, correlation_id=None
):
    actor = shared_security(actor)
    employee = target_employee(actor, employee_id, write=True)
    key = idempotency_key(key)
    reason = payload.get("reason", "")
    if employee.user_id != actor.pk and not reason.strip():
        raise ValidationError({"reason": ["Укажите причину ввода за сотрудника."]})
    reason = reason or "Самостоятельное изменение рабочего времени"
    canonical = json.dumps(
        {"employee_id": employee.pk, "payload": payload},
        default=str,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    request_hash = hashlib.sha256(canonical.encode()).hexdigest()
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
            [f"cp-time:idempotency:{actor.pk}:{route}:{key}"],
        )
    previous_request = IdempotencyRequest.objects.filter(actor=actor, route=route, key=key).first()
    if previous_request:
        if previous_request.request_hash != request_hash:
            raise Conflict("Ключ уже использован с другим запросом.", code="idempotency_conflict")
        # Replays do not change data, but may not reveal a scope that has since been revoked.
        from datetime import date

        for day in previous_request.response["days"]:
            authorize_date(actor, employee, date.fromisoformat(day["work_date"]))
        if copy_day:
            authorize_date(actor, employee, payload["source_date"])
        return previous_request.response

    creates = [dict(item) for item in payload.get("create", [])]
    updates = [dict(item) for item in payload.get("update", [])]
    deletes = [dict(item) for item in payload.get("delete", [])]
    ids = [item["id"] for item in [*updates, *deletes]]
    if len(ids) != len(set(ids)):
        raise ValidationError("ID повторяется в пакете.")
    originals = {
        entry.pk: entry
        for entry in visible_entries(actor).filter(pk__in=ids, day__employee=employee)
    }
    if len(originals) != len(ids):
        raise NotFound()
    write_dates = {item["work_date"] for item in creates}
    write_dates |= {original.day.work_date for original in originals.values()}
    write_dates |= {item["work_date"] for item in updates if "work_date" in item}
    dates = set(write_dates)
    if copy_day:
        if payload["source_date"] == payload["target_date"]:
            raise ValidationError("Выберите другой день.")
        write_dates.add(payload["target_date"])
        dates |= {payload["target_date"], payload["source_date"]}
        authorize_date(actor, employee, payload["source_date"])
    if not dates:
        raise ValidationError("Пустой пакет.")
    for work_date in write_dates:
        authorize_date(actor, employee, work_date, write=True)
        if work_date > business_today():
            raise ValidationError({"work_date": ["Будущие фактические трудозатраты запрещены."]})
    periods = lock_periods(dates, write_dates)
    sheets = lock_sheets(employee, periods, write_dates)
    days = lock_days(employee, dates)
    current_entries = {
        entry.pk: entry
        for entry in TimeEntry.objects.select_for_update().filter(pk__in=ids).order_by("pk")
    }
    for item in [*updates, *deletes]:
        entry = current_entries[item["id"]]
        if entry.is_deleted or entry.revision != item["expected_revision"]:
            raise Conflict()
    if copy_day:
        source = days[payload["source_date"]]
        if source.revision != payload["expected_source_revision"]:
            raise Conflict("Исходный день изменился. Обновите данные.")
        source_entries = list(
            TimeEntry.objects.filter(day=source, is_deleted=False).order_by("pk")[:101]
        )
        if not source_entries or len(source_entries) > 100:
            raise ValidationError("Для копирования нужно от 1 до 100 записей в исходном дне.")
        creates = [
            {
                **{name: getattr(entry, name) for name in DATA_FIELDS if name != "work_date"},
                "work_date": payload["target_date"],
            }
            for entry in source_entries
        ]
    if not 1 <= len(creates) + len(updates) + len(deletes) <= 100:
        raise ValidationError("Допустимо от 1 до 100 операций.")
    policy = TimeEntryPolicy.objects.get(pk=1)
    changed, deleted_ids = [], []
    for data in creates:
        entry = TimeEntry(
            created_by=actor,
            updated_by=actor,
            source="manual" if employee.user_id == actor.pk else "manager",
        )
        update_entry_data(
            entry,
            data,
            employee=employee,
            actor=actor,
            days=days,
            periods=periods,
            sheets=sheets,
            policy=policy,
            new=True,
        )
        changed.append(
            save_entry(
                entry,
                actor=actor,
                before={},
                reason=reason,
                correlation_id=correlation_id,
                action="created",
            )
        )
    for data in updates:
        entry = current_entries[data["id"]]
        before = dict(EntrySerializer(entry).data)
        fields = {key: value for key, value in data.items() if key in DATA_FIELDS}
        if not fields:
            raise ValidationError("Укажите изменяемые поля записи.")
        entry.revision += 1
        update_entry_data(
            entry,
            fields,
            employee=employee,
            actor=actor,
            days=days,
            periods=periods,
            sheets=sheets,
            policy=policy,
            new=False,
        )
        changed.append(
            save_entry(
                entry,
                actor=actor,
                before=before,
                reason=reason,
                correlation_id=correlation_id,
                action="updated",
            )
        )
    for data in deletes:
        entry = current_entries[data["id"]]
        before = dict(EntrySerializer(entry).data)
        entry.is_deleted, entry.deleted_at = True, timezone.now()
        entry.updated_by = actor
        entry.revision += 1
        save_entry(
            entry,
            actor=actor,
            before=before,
            reason=reason,
            correlation_id=correlation_id,
            action="deleted",
        )
        deleted_ids.append(entry.pk)
    from apps.calculations.selectors import default_rule
    from apps.calculations.services import recalculate_day

    calculations = {}
    for work_date in sorted(write_dates):
        day = days[work_date]
        total = (
            TimeEntry.objects.filter(day=day, is_deleted=False).aggregate(
                value=Sum("duration_minutes")
            )["value"]
            or 0
        )
        if total > 1440:
            raise ValidationError(
                {"duration_minutes": [f"Сумма за {work_date.isoformat()} превышает 1440 минут."]}
            )
        day.revision += 1
        day.save(update_fields=["revision", "updated_at"])
        period = periods[work_date.replace(day=1)]
        calculations[work_date] = recalculate_day(day, period.calculation_rule or default_rule())
    for sheet in sheets.values():
        sheet.revision += 1
        sheet.save(update_fields=["revision", "updated_at"])
    result = {
        "entries": changed,
        "deleted_ids": deleted_ids,
        "days": [
            day_summary(actor, employee, day, calculations[day]) for day in sorted(write_dates)
        ],
    }
    IdempotencyRequest.objects.create(
        actor=actor, route=route, key=key, request_hash=request_hash, response=result
    )
    return result


@transaction.atomic
def update_policy(*, actor, expected_revision, reason, values, correlation_id=None):
    begin_change(actor, reason)
    policy = locked(TimeEntryPolicy, 1, expected_revision)
    before = dict(PolicySerializer(policy).data)
    if not values or set(values) - {
        "allow_unallocated_service",
        "allow_unallocated_concessionaire",
    }:
        raise ValidationError("Укажите изменяемые настройки.")
    for key, value in values.items():
        setattr(policy, key, value)
    policy.revision += 1
    policy.full_clean()
    policy.save()
    record(
        actor=actor,
        action="time_entry_policy.updated",
        object_type=policy._meta.label,
        object_id=1,
        before=before,
        after=dict(PolicySerializer(policy).data),
        reason=reason,
        correlation_id=correlation_id,
    )
    return policy
