"""Audited export from one transactionally consistent, scoped report version."""

import hashlib
import json
from datetime import date
from uuid import uuid4

from django.db import transaction

from apps.audit.services import record
from apps.calculations.models import content_hash
from apps.calculations.selectors import lock_read_periods
from apps.time_entries.services import shared_security
from common.errors import Conflict

from .dataset import calendar_days
from .one_c import FORMAT_VERSION as ONE_C_FORMAT
from .one_c import TEMPLATE as ONE_C_TEMPLATE
from .one_c import OneCWorkbook
from .selectors import monthly_report
from .summary import summary_report
from .xlsx import ReportWorkbook


@transaction.atomic
def export_xlsx(
    *,
    actor,
    kind="bundle",
    month=None,
    date_from=None,
    date_to=None,
    final=False,
    correlation_id=None,
    **filters,
):
    actor = shared_security(actor)
    if kind != "summary":
        date_from, date_to = month, date.fromisoformat(calendar_days(month)[-1]["date"])
    lock_read_periods(date_from, date_to)
    monthly = (
        monthly_report(actor=actor, month=month, _full=True, **filters)
        if kind in {"monthly", "bundle"}
        else None
    )
    status = filters.pop("status", None)
    summaries = (
        [
            summary_report(
                actor=actor,
                date_from=date_from,
                date_to=date_to,
                grouping=grouping,
                _full=True,
                _status=status,
                **filters,
            )
            for grouping in ("base",)
        ]
        if kind != "monthly"
        else []
    )
    preview = bool(monthly and monthly["preview"]) or any(
        item["preview"] or item["provisional"] for item in summaries
    )
    if final and preview:
        raise Conflict(
            "Окончательная выгрузка доступна после закрытия периода с утверждёнными правилами.",
            code="report_not_final",
        )
    export_id = str(uuid4())
    basis = {
        "kind": kind,
        "date_from": date_from.isoformat(),
        "date_to": date_to.isoformat(),
        "filters": {**filters, **({"status": status} if status else {})},
        "monthly_hash": monthly["input_hash"] if monthly else None,
        "summary_hashes": [item["input_hash"] for item in summaries],
        "preview": preview,
    }
    digest = content_hash(basis)
    format_version = ONE_C_FORMAT if kind == "one_c" else "CP_TIME_OFFICIAL_XLSX_V1"
    book = OneCWorkbook(preview) if kind == "one_c" else ReportWorkbook(preview)
    if monthly:
        book.monthly(monthly)
    for summary in summaries:
        if kind == "one_c":
            book.one_c(summary)
        else:
            book.summary(summary)
    metadata = [
        ("Система", "CP Time"),
        ("Формат", format_version),
        (
            "Шаблон SHA-256",
            hashlib.sha256(ONE_C_TEMPLATE.read_bytes()).hexdigest()
            if kind == "one_c"
            else "c15bfe4bf0707dc103aaa9647a998adee4a4fedfca846a03c54f5e5c2cbb69db",
        ),
        ("Идентификатор выгрузки", export_id),
        ("Начало периода", date_from.isoformat()),
        ("Конец периода", date_to.isoformat()),
        ("Статус", "Предварительный" if preview else "Снимок закрытого периода"),
        ("Пользователь", actor.username),
        ("Хеш исходных данных", digest),
        ("Фильтры", json.dumps(basis["filters"], ensure_ascii=False, sort_keys=True)),
        ("Табель", "Фактические десятичные часы по официальному образцу. 1,5 = 1 ч 30 мин."),
        (
            "Свод",
            "Приведённые десятичные часы. "
            "Доля от полного приведённого времени сотрудника до фильтров.",
        ),
        (
            "Округление",
            "Приведённые минуты: 6 знаков. Доли: 0,01%, метод наибольших остатков. "
            "Часы записаны числом в формате исходного образца.",
        ),
    ]
    if kind == "one_c":
        metadata = [(key, value) for key, value in metadata if key not in {"Табель", "Свод"}]
        metadata.append(("Колонки", "таб.ном | сотрудник | сервис | концедент | %"))
        metadata.append(("Проценты", "Числа 0–100, два знака. Полная база сотрудника до фильтров."))
    if monthly:
        metadata.extend(
            [
                ("Месячный набор", monthly["input_hash"]),
                ("Источник табеля", monthly["source"]),
                ("Закрытие табеля", monthly["closure_id"] or "Период открыт"),
            ]
        )
    if summaries:
        metadata.append(
            (
                "Базы процентов сотрудников (приведённые минуты)",
                json.dumps(
                    {
                        employee["personnel_number"]: employee["denominator"]["weighted_minutes"]
                        for employee in summaries[0]["employees"]
                    },
                    ensure_ascii=False,
                ),
            )
        )
        metadata.extend(
            (f"Правило {rule['version']}", f"{rule['status']} · {rule['config_hash']}")
            for rule in summaries[0]["rules"]
        )
        metadata.extend(
            (
                f"Месяц {period['month']}",
                f"{period['status'] or 'Не открыт'} · закрытие {period['closure_id']} · "
                f"{period['input_hash']}",
            )
            for period in summaries[0]["periods"]
        )
        metadata.append(("Сформировано", summaries[0]["generated_at"].isoformat()))
    elif monthly:
        metadata.append(("Сформировано", monthly["generated_at"].isoformat()))
    book.metadata(metadata)
    data = book.finish()
    file_hash = hashlib.sha256(data).hexdigest()
    record(
        actor=actor,
        action="report.xlsx_exported",
        object_type="reports.Export",
        object_id=export_id,
        before={},
        after={
            **basis,
            "input_hash": digest,
            "file_sha256": file_hash,
            "byte_size": len(data),
            "format_version": format_version,
        },
        reason="Выгрузка для 1С XLSX" if kind == "one_c" else "Выгрузка табеля и свода XLSX",
        correlation_id=correlation_id,
    )
    filename = f"cp-time_{kind}_{date_from}_{date_to}.xlsx"
    if kind == "one_c":
        filename = "для 1С (предварительно).xlsx" if preview else "для 1С.xlsx"
    return data, filename, export_id, digest, file_hash
