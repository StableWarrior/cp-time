'use client';
import { useState } from 'react';
import { Button, Checkbox, DataTable, StatusBadge, type ColumnDef } from '@cp-time/ui';
import { ChevronDown, ChevronRight } from 'lucide-react';
import { dateLabel } from '@cp-time/shared/dates';
import type { MonthlyReport, ReportGroup, ReportRow, CellSelection } from './types';
type MatrixRow = { id: string; group: ReportGroup; detail: ReportRow | null };
const weekdays = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс'];
export const APPROVABLE = ['DRAFT', 'RETURNED'];
export type ApprovalSelection = { picked: ReportGroup[]; onChange: (next: ReportGroup[]) => void };
export function ReportMatrix({
  data,
  onCell,
  approval,
}: {
  data: MonthlyReport;
  onCell: (value: CellSelection) => void;
  approval?: ApprovalSelection | undefined;
}) {
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set());
  const rows: MatrixRow[] = data.groups.flatMap((group) => [
    { id: group.id, group, detail: null },
    ...(expanded.has(group.id)
      ? group.rows.map((detail) => ({ id: detail.id, group, detail }))
      : []),
  ]);
  // У сотрудника может быть несколько строк (назначений), но табель один: берём первую.
  const approvable = data.groups.filter(
    (group, index, all) =>
      APPROVABLE.includes(group.status) &&
      all.findIndex((other) => other.timesheet_id === group.timesheet_id) === index,
  );
  const isPicked = (group: ReportGroup) =>
    !!approval?.picked.some((item) => item.timesheet_id === group.timesheet_id);
  const allPicked = approvable.length > 0 && approvable.every(isPicked);
  const toggle = (group: ReportGroup, value: boolean) =>
    approval?.onChange(
      value
        ? [...approval.picked.filter((item) => item.timesheet_id !== group.timesheet_id), group]
        : approval.picked.filter((item) => item.timesheet_id !== group.timesheet_id),
    );
  const columns: ColumnDef<MatrixRow>[] = [
    {
      id: 'person',
      header: () => (
        <div className="report-person-header">
          {approval && (
            <Checkbox
              aria-label="Выбрать все табели на странице, доступные для согласования"
              disabled={!approvable.length}
              checked={allPicked ? true : approval.picked.length ? 'indeterminate' : false}
              onCheckedChange={(value) => approval.onChange(value === true ? approvable : [])}
            />
          )}
          <span>Сотрудник</span>
        </div>
      ),
      cell: ({ row }) =>
        row.original.detail ? (
          <span className="report-detail-indent">{row.original.group.personnel_number}</span>
        ) : (
          <div className={approval ? 'report-person has-check' : 'report-person'}>
            <div className="report-person-main">
              {approval &&
                (approvable.some((item) => item.id === row.original.group.id) ? (
                  <Checkbox
                    aria-label={`Выбрать табель ${row.original.group.personnel_number} для согласования`}
                    checked={isPicked(row.original.group)}
                    onCheckedChange={(value) => toggle(row.original.group, value === true)}
                  />
                ) : (
                  <span className="report-person-check-spacer" aria-hidden="true" />
                ))}
              <Button
                id={`report-toggle-${row.original.id}`}
                variant="ghost"
                aria-label={`${expanded.has(row.original.id) ? 'Свернуть' : 'Развернуть'} строки ${row.original.group.personnel_number}`}
                aria-expanded={expanded.has(row.original.id)}
                disabled={row.original.group.rows.length === 0}
                onClick={() => {
                  const triggerId = `report-toggle-${row.original.id}`;
                  setExpanded((previous) => {
                    const next = new Set(previous);
                    if (next.has(row.original.id)) next.delete(row.original.id);
                    else next.add(row.original.id);
                    return next;
                  });
                  requestAnimationFrame(() => document.getElementById(triggerId)?.focus());
                }}
              >
                {expanded.has(row.original.id) ? (
                  <ChevronDown size={16} />
                ) : (
                  <ChevronRight size={16} />
                )}
                <span>
                  {row.original.group.employee_name}
                  <small>№ {row.original.group.personnel_number}</small>
                </span>
              </Button>
            </div>
            <StatusBadge status={row.original.group.status} />
          </div>
        ),
    },
    {
      id: 'position',
      header: 'Должность / подразделение',
      cell: ({ row }) => (
        <div className="report-position">
          {row.original.group.position_name}
          <small>{row.original.group.department_name}</small>
        </div>
      ),
    },
    {
      id: 'rate',
      header: 'Разбивка по часам',
      cell: ({ row }) => row.original.detail?.rate_type_name || <strong>Всего фактически</strong>,
    },
    ...(
      [
        ['service_name', 'Сервис'],
        ['concessionaire_name', 'Концедент'],
        ['work_type_name', 'Вид работ'],
      ] as const
    ).map(([key, title]) => ({
      id: key,
      header: title,
      cell: ({ row }: { row: { original: MatrixRow } }) => (
        <span className="report-dimension">{row.original.detail?.[key] || '—'}</span>
      ),
    })),
    ...data.days.map((day, index): ColumnDef<MatrixRow> => ({
      id: day.date,
      header: () => (
        <span
          className={day.is_weekend ? 'report-day-heading calendar-weekend' : 'report-day-heading'}
          title={dateLabel(day.date, { dateStyle: 'full' })}
        >
          {day.day}
          <small>{weekdays[day.weekday - 1]}</small>
        </span>
      ),
      meta: { numeric: true },
      cell: ({ row }) => {
        const { group, detail } = row.original;
        const cell = (detail ?? group).cells[index];
        const triggerId = `report-cell-${detail?.id ?? group.id}-${day.date}`;
        return (
          <span className={day.is_weekend ? 'report-day-cell calendar-weekend' : 'report-day-cell'}>
            {cell ? (
              <Button
                id={triggerId}
                variant="ghost"
                className="report-cell-button"
                aria-label={`${group.personnel_number}, ${dateLabel(day.date, { day: 'numeric', month: 'long' })}, ${cell.hours} ч:мм${detail ? `, ${detail.service_name}` : ''}`}
                onClick={() => {
                  const ids = new Set(cell.entry_ids);
                  onCell({
                    triggerId,
                    group,
                    row: detail,
                    day,
                    cell,
                    entries: data.entries.filter((entry) => ids.has(entry.id)),
                    generatedAt: data.generated_at,
                    source: data.source,
                  });
                }}
              >
                {cell.hours}
              </Button>
            ) : (
              <span className="report-empty-cell" aria-label="Нет записей">
                —
              </span>
            )}
          </span>
        );
      },
    })),
    {
      id: 'total',
      header: 'Отработано, ч:мм',
      meta: { numeric: true },
      cell: ({ row }) => (
        <strong className="report-row-total">
          {(row.original.detail ?? row.original.group).total.hours}
        </strong>
      ),
    },
  ];
  return (
    <section className="report-matrix" aria-label="Месячная матрица">
      <div className="report-matrix-tools">
        <p className="muted">
          Раскройте сотрудника для разбивки. Нажмите время в ячейке, чтобы увидеть записи дня.
        </p>
        <Button
          variant="ghost"
          onClick={() =>
            setExpanded(expanded.size ? new Set() : new Set(data.groups.map((group) => group.id)))
          }
        >
          {expanded.size ? 'Свернуть все строки' : 'Раскрыть все строки'}
        </Button>
      </div>
      <DataTable
        data={rows}
        columns={columns}
        rowId={(row) => row.id}
        label="График работы по дням месяца"
        emptyTitle="Подходящих табелей нет"
        emptyDescription="Измените месяц или фильтры. В отчёт входят табели подготовленного периода."
      />
    </section>
  );
}
