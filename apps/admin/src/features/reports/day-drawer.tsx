'use client';
import { useState } from 'react';
import { Drawer, Pagination, StatusBadge } from '@cp-time/ui';
import { dateLabel } from '@cp-time/shared/dates';
import { duration, label } from '@cp-time/shared/format';
import type { CellSelection } from './types';
export function ReportDayDrawer({
  selection,
  onClose,
}: {
  selection: CellSelection;
  onClose: () => void;
}) {
  const [page, setPage] = useState(1);
  const entries = selection.entries.slice((page - 1) * 20, page * 20);
  return (
    <Drawer
      open
      title="Записи выбранного дня"
      description={dateLabel(selection.day.date, { dateStyle: 'full' })}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      onCloseAutoFocus={(event) => {
        event.preventDefault();
        document.getElementById(selection.triggerId)?.focus();
      }}
    >
      <div className="stack-lg">
        <div>
          <h2>{selection.group.employee_name}</h2>
          <p className="muted">
            № {selection.group.personnel_number} · {selection.group.department_name}
          </p>
        </div>
        <StatusBadge status={selection.group.status} />
        <div className="report-day-total">
          <span>Фактическое время в ячейке</span>
          <strong>
            {selection.cell.hours}
            <small> ч:мм</small>
          </strong>
        </div>
        <p className="muted">
          {selection.source === 'snapshot'
            ? 'Записи из снимка закрытого месяца.'
            : 'Сведения на момент формирования отчёта.'}{' '}
          {new Intl.DateTimeFormat('ru-RU', {
            dateStyle: 'short',
            timeStyle: 'short',
            timeZone: 'Asia/Vladivostok',
          }).format(new Date(selection.generatedAt))}
        </p>
        <ol className="review-entries">
          {entries.map((entry) => (
            <li key={entry.id}>
              <div className="review-entry-heading">
                <h3>{label(entry.labels, 'service_name')}</h3>
                <strong>{duration(entry.duration_minutes)}</strong>
              </div>
              <p className="muted">
                {label(entry.labels, 'concessionaire_name')} ·{' '}
                {label(entry.labels, 'work_type_name')}
              </p>
              <p className="muted">{label(entry.labels, 'rate_type_name')}</p>
              <p className="review-comment">{entry.comment || 'Без комментария'}</p>
            </li>
          ))}
        </ol>
        <Pagination
          page={page}
          pageSize={20}
          count={selection.entries.length}
          onPageChange={setPage}
        />
      </div>
    </Drawer>
  );
}
