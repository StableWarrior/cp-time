from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.accounts.models import User
from apps.accounts.roles import Role, roles_for
from apps.approvals.models import TimesheetApproval
from apps.audit.services import record
from apps.calculations.models import CalculationRuleVersion, CalculationSnapshot, content_hash
from apps.calculations.selectors import default_rule, preview
from apps.time_entries.models import TimeEntry, TimeEntryRevision
from apps.time_entries.serializers import EntrySerializer
from apps.time_entries.services import shared_security
from common.dates import business_today
from common.errors import Conflict
from common.mutations import locked

from .models import PeriodClosure, PeriodReopening, ReportingPeriod, Timesheet
from .permissions import (
    can_direct_approve,
    can_reopen,
    eligible_approver,
    require_approver,
    require_period_operator,
)
from .selectors import expected_employees, visible_timesheets
from .serializers import PeriodSerializer, TimesheetSerializer


def valid_reason(reason):
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 500:
        raise ValidationError({"reason": ["Укажите причину до 500 символов."]})


def require_open(period):
    if period.status != ReportingPeriod.Status.OPEN:
        raise Conflict("Период закрыт.", code="period_closed")


def sheet_content(sheet):
    entries = list(
        TimeEntry.objects.filter(timesheet=sheet, is_deleted=False)
        .select_related("day")
        .order_by("pk")
    )
    rule = sheet.period.calculation_rule or default_rule()
    payload = {
        "employee_id": sheet.employee_id,
        "month": sheet.period.month.isoformat(),
        "rule_version_id": rule.pk,
        "config_hash": rule.config_hash,
        "entries": [dict(EntrySerializer(entry).data) for entry in entries],
    }
    return payload, content_hash(payload)


def log_transition(sheet, *, actor, decision, reason, before, payload=None, correlation_id=None):
    sheet.revision += 1
    sheet.save()
    after = dict(TimesheetSerializer(sheet).data)
    TimesheetApproval.objects.create(
        timesheet=sheet,
        timesheet_revision=sheet.revision,
        input_revision=before["revision"],
        decision=decision,
        before_status=before["status"],
        after_status=sheet.status,
        actor=actor,
        reason=reason,
        payload=payload or {},
    )
    record(
        actor=actor,
        action=f"timesheet.{decision.lower()}",
        object_type=sheet._meta.label,
        object_id=sheet.pk,
        before=before,
        after=after,
        reason=reason,
        correlation_id=correlation_id,
    )


def lock_sheets(actor, requests):
    ids = [item["id"] for item in requests]
    if not ids or len(ids) > 100 or len(ids) != len(set(ids)):
        raise ValidationError("Укажите 1–100 разных табелей.")
    visible = list(visible_timesheets(actor).filter(pk__in=ids).values_list("id", "period_id"))
    if len(visible) != len(ids):
        raise NotFound()
    periods = {
        period.pk: period
        for period in ReportingPeriod.objects.select_for_update()
        .filter(pk__in=[period_id for _, period_id in visible])
        .order_by("month")
    }
    sheets = list(
        Timesheet.objects.select_for_update(of=("self",))
        .filter(pk__in=ids)
        .select_related("employee__person")
        .order_by("pk")
    )
    revisions = {item["id"]: item["expected_revision"] for item in requests}
    for sheet in sheets:
        sheet.period = periods[sheet.period_id]
        require_open(sheet.period)
        if sheet.revision != revisions[sheet.pk]:
            raise Conflict()
    return sheets


def apply_transition(sheet, *, actor, action, reason, approver_id=None, correlation_id=None):
    before = dict(TimesheetSerializer(sheet).data)
    state = sheet.status
    payload = {}
    if action == "ASSIGNED":
        if Role.ADMIN not in roles_for(actor):
            raise PermissionDenied()
        if state not in {
            Timesheet.Status.DRAFT,
            Timesheet.Status.RETURNED,
            Timesheet.Status.PENDING_APPROVAL,
        }:
            raise Conflict("Сначала верните согласованный табель на доработку.")
        approver = User.objects.filter(pk=approver_id).first()
        if approver is None or not eligible_approver(approver, sheet):
            raise ValidationError(
                {
                    "approver_id": [
                        "Выберите другого активного согласующего с доступом ко всему месяцу."
                    ]
                }
            )
        sheet.approver = approver
        payload = {"approver_id": approver.pk}
    elif action == "ASSIGN_AND_SUBMIT":
        if Role.ADMIN not in roles_for(actor):
            raise PermissionDenied()
        if state not in {Timesheet.Status.DRAFT, Timesheet.Status.RETURNED}:
            raise Conflict("Табель уже отправлен или согласован.")
        if not sheet.employee.is_active or not sheet.employee.person.is_active:
            raise Conflict("Сотрудник архивирован.")
        # Назначить согласующего
        approver = User.objects.filter(pk=approver_id).first()
        if approver is None or not eligible_approver(approver, sheet):
            raise ValidationError(
                {
                    "approver_id": [
                        "Выберите другого активного согласующего с доступом ко всему месяцу."
                    ]
                }
            )
        sheet.approver = approver
        # Отправить на согласование (аналогично SUBMITTED, но от имени админа)
        source, digest = sheet_content(sheet)
        if not source["entries"]:
            raise Conflict(
                "Пустой табель пока нельзя отправить; правила отсутствий не утверждены.",
                code="empty_timesheet",
            )
        sheet.status = Timesheet.Status.PENDING_APPROVAL
        sheet.submitted_by, sheet.submitted_at = actor, timezone.now()
        sheet.approved_by, sheet.approved_at, sheet.return_reason = None, None, ""
        payload = {"approver_id": approver.pk, "input_hash": digest}
        action = "SUBMITTED"  # для логирования используем SUBMITTED
    elif action == "SUBMITTED":
        if sheet.employee.user_id != actor.pk:
            raise PermissionDenied("Отправить табель может только его владелец.")
        if state not in {Timesheet.Status.DRAFT, Timesheet.Status.RETURNED}:
            raise Conflict("Табель уже отправлен или согласован.")
        if not sheet.employee.is_active or not sheet.employee.person.is_active:
            raise Conflict("Сотрудник архивирован.")
        if sheet.approver_id is None or not eligible_approver(sheet.approver, sheet):
            raise Conflict("Нужно назначить действующего согласующего.", code="approver_required")
        source, digest = sheet_content(sheet)
        if not source["entries"]:
            raise Conflict(
                "Пустой табель пока нельзя отправить; правила отсутствий не утверждены.",
                code="empty_timesheet",
            )
        sheet.status = Timesheet.Status.PENDING_APPROVAL
        sheet.submitted_by, sheet.submitted_at = actor, timezone.now()
        sheet.approved_by, sheet.approved_at, sheet.return_reason = None, None, ""
        payload = {"input_hash": digest}
    elif action == "APPROVED_DIRECT":
        if state not in {Timesheet.Status.DRAFT, Timesheet.Status.RETURNED}:
            raise Conflict("Табель уже отправлен или согласован.")
        if not sheet.employee.is_active or not sheet.employee.person.is_active:
            raise Conflict("Сотрудник архивирован.")
        if not can_direct_approve(actor, sheet):
            raise PermissionDenied("Нет права согласовать этот табель.")
        source, digest = sheet_content(sheet)
        if not source["entries"]:
            raise Conflict("Пустой табель согласовать нельзя.", code="empty_timesheet")
        sheet.approver = actor
        sheet.status = Timesheet.Status.APPROVED
        sheet.approved_by, sheet.approved_at, sheet.return_reason = actor, timezone.now(), ""
        payload = {"input_hash": digest, "direct": True}
        if sheet.employee.user_id == actor.pk:
            payload["self"] = True
        action = "APPROVED"
    elif action == "APPROVED":
        require_approver(actor, sheet)
        if state != Timesheet.Status.PENDING_APPROVAL:
            raise Conflict("Согласовать можно только отправленный табель.")
        source, digest = sheet_content(sheet)
        submission = sheet.decisions.filter(decision="SUBMITTED").order_by("-id").first()
        if (
            not source["entries"]
            or submission is None
            or submission.payload.get("input_hash") != digest
        ):
            raise Conflict("Содержимое изменилось после отправки; требуется возврат.")
        sheet.status = Timesheet.Status.APPROVED
        sheet.approved_by, sheet.approved_at = actor, timezone.now()
        payload = {"input_hash": digest}
    elif action == "RETURNED":
        if state == Timesheet.Status.PENDING_APPROVAL:
            require_approver(actor, sheet)
        elif state == Timesheet.Status.APPROVED:
            require_period_operator(actor)
        else:
            raise Conflict("Вернуть можно отправленный или согласованный табель.")
        sheet.status = Timesheet.Status.RETURNED
        sheet.approved_by, sheet.approved_at, sheet.return_reason = None, None, reason
    else:
        raise ValueError("Unknown timesheet action")
    log_transition(
        sheet,
        actor=actor,
        decision=action,
        reason=reason,
        before=before,
        payload=payload,
        correlation_id=correlation_id,
    )
    return sheet


@transaction.atomic
def transition(*, actor, requests, action, reason, approver_id=None, correlation_id=None):
    actor = shared_security(actor)
    valid_reason(reason)
    sheets = lock_sheets(actor, requests)
    for sheet in sheets:
        apply_transition(
            sheet,
            actor=actor,
            action=action,
            reason=reason,
            approver_id=approver_id,
            correlation_id=correlation_id,
        )
    return sheets


def period_audit(period, *, actor, action, reason, before, correlation_id, extra=None):
    period.save()
    record(
        actor=actor,
        action=f"period.{action}",
        object_type=period._meta.label,
        object_id=period.pk,
        before=before,
        after={**dict(PeriodSerializer(period).data), **(extra or {})},
        reason=reason,
        correlation_id=correlation_id,
    )


@transaction.atomic
def prepare_period(*, actor, pk, expected_revision, reason, correlation_id=None):
    actor = shared_security(actor)
    require_period_operator(actor)
    valid_reason(reason)
    period = locked(ReportingPeriod, pk, expected_revision)
    require_open(period)
    before = dict(PeriodSerializer(period).data)
    roster = list(expected_employees(period).values_list("pk", flat=True))
    for employee_id in roster:
        Timesheet.objects.get_or_create(period=period, employee_id=employee_id)
    period.revision += 1
    period_audit(
        period,
        actor=actor,
        action="prepared",
        reason=reason,
        before=before,
        correlation_id=correlation_id,
        extra={"employee_ids": roster},
    )
    return period


def freeze_sheet(sheet, closure, actor):
    source, digest = sheet_content(sheet)
    report = preview(
        actor=actor,
        employee_id=sheet.employee_id,
        date_from=sheet.period.month,
        date_to=sheet.period.end_date,
    )
    calculation = {key: report[key] for key in ("totals", "days", "lines", "groups", "rules")}
    revisions = [
        {
            "entry_id": entry["id"],
            "revision": entry["revision"],
            "entry_revision_id": TimeEntryRevision.objects.get(
                entry_id=entry["id"], revision=entry["revision"]
            ).pk,
        }
        for entry in source["entries"]
    ]
    payload = {
        "format_version": 1,
        "employee": {
            "id": sheet.employee_id,
            "person_id": sheet.employee.person_id,
            "full_name": sheet.employee.person.full_name,
            "personnel_number": sheet.employee.personnel_number,
        },
        "source": source,
        "rule": {
            "id": closure.rule_version_id,
            "version": closure.rule_version.version,
            "config": closure.rule_version.config(),
            "config_hash": closure.rule_version.config_hash,
            "approved_by_id": closure.rule_version.approved_by_id,
            "approved_at": closure.rule_version.approved_at.isoformat(),
        },
        "entry_revisions": revisions,
        "directory_requisites": [
            {
                "entry_id": entry.pk,
                "service_external_id": entry.service.external_id if entry.service else None,
                "concessionaire_external_id": entry.concessionaire.external_id
                if entry.concessionaire
                else None,
            }
            for entry in TimeEntry.objects.filter(timesheet=sheet, is_deleted=False)
            .select_related("service", "concessionaire")
            .order_by("pk")
        ],
        "calculation": calculation,
        "approved_by_id": sheet.approved_by_id,
        "approved_at": sheet.approved_at.isoformat(),
    }
    departments = list(
        sheet.employee.assignments.filter(valid_from__lte=sheet.period.end_date)
        .filter(Q(valid_to__isnull=True) | Q(valid_to__gt=sheet.period.month))
        .values_list("department_id", flat=True)
        .distinct()
    )
    return CalculationSnapshot.objects.create(
        closure=closure,
        timesheet=sheet,
        timesheet_revision=sheet.revision,
        rule_version=closure.rule_version,
        input_hash=digest,
        result_hash=content_hash(payload),
        payload=payload,
        department_ids=sorted(departments),
    )


@transaction.atomic
def close_period(*, actor, pk, expected_revision, reason, correlation_id=None):
    actor = shared_security(actor)
    require_period_operator(actor)
    valid_reason(reason)
    period = locked(ReportingPeriod, pk, expected_revision)
    require_open(period)
    if period.end_date >= business_today():
        raise Conflict("Закрыть можно только завершённый месяц.", code="month_not_finished")
    rule = period.calculation_rule or default_rule()
    if rule.status != CalculationRuleVersion.Status.APPROVED:
        raise Conflict("Расчётные правила ещё не утверждены.", code="rule_not_approved")
    rule.rules()
    roster = list(expected_employees(period).values_list("pk", flat=True))
    sheets = list(
        Timesheet.objects.select_for_update(of=("self",))
        .filter(period=period)
        .select_related("employee__person")
        .order_by("pk")
    )
    if not roster or {sheet.employee_id for sheet in sheets} != set(roster):
        raise Conflict(
            "Состав табелей не совпадает с трудоустройствами месяца. Подготовьте состав.",
            code="roster_incomplete",
        )
    if any(sheet.status != Timesheet.Status.APPROVED for sheet in sheets):
        raise Conflict("Все табели месяца должны быть согласованы.", code="unapproved_timesheets")
    for sheet in sheets:
        sheet.period = period
        source, digest = sheet_content(sheet)
        evidence = sheet.decisions.filter(
            decision="APPROVED", timesheet_revision=sheet.revision, actor_id=sheet.approved_by_id
        ).first()
        if (
            not source["entries"]
            or evidence is None
            or evidence.payload.get("input_hash") != digest
        ):
            raise Conflict("Нет действующего согласования текущих данных.", code="approval_invalid")
    before = dict(PeriodSerializer(period).data)
    closure = PeriodClosure.objects.create(
        period=period,
        period_revision=period.revision + 1,
        rule_version=rule,
        roster=roster,
        actor=actor,
        reason=reason,
    )
    for sheet in sheets:
        old = dict(TimesheetSerializer(sheet).data)
        sheet.status = Timesheet.Status.CLOSED
        log_transition(
            sheet,
            actor=actor,
            decision="CLOSED",
            reason=reason,
            before=old,
            payload={"closure_id": closure.pk},
            correlation_id=correlation_id,
        )
        freeze_sheet(sheet, closure, actor)
    period.status = ReportingPeriod.Status.CLOSED
    period.active_closure = closure
    period.calculation_rule = rule
    period.closed_at, period.closed_by = timezone.now(), actor
    period.revision += 1
    period_audit(
        period,
        actor=actor,
        action="closed",
        reason=reason,
        before=before,
        correlation_id=correlation_id,
    )
    return period


@transaction.atomic
def reopen_period(*, actor, pk, expected_revision, reason, correlation_id=None):
    actor = shared_security(actor)
    if not can_reopen(actor):
        raise PermissionDenied("Нужно отдельное полномочие повторного открытия периода.")
    valid_reason(reason)
    period = locked(ReportingPeriod, pk, expected_revision)
    if period.status != ReportingPeriod.Status.CLOSED or period.active_closure_id is None:
        raise Conflict("Нет закрытого периода со снимками.")
    before = dict(PeriodSerializer(period).data)
    sheets = list(Timesheet.objects.select_for_update().filter(period=period).order_by("pk"))
    reopening = PeriodReopening.objects.create(
        closure=period.active_closure,
        period_revision=period.revision + 1,
        actor=actor,
        reason=reason,
    )
    for sheet in sheets:
        old = dict(TimesheetSerializer(sheet).data)
        sheet.status = Timesheet.Status.RETURNED
        sheet.approved_by, sheet.approved_at, sheet.return_reason = None, None, reason
        log_transition(
            sheet,
            actor=actor,
            decision="REOPENED",
            reason=reason,
            before=old,
            payload={"reopening_id": reopening.pk},
            correlation_id=correlation_id,
        )
    period.status = ReportingPeriod.Status.OPEN
    period.active_closure, period.closed_at, period.closed_by = None, None, None
    period.revision += 1
    period_audit(
        period,
        actor=actor,
        action="reopened",
        reason=reason,
        before=before,
        correlation_id=correlation_id,
    )
    return period
