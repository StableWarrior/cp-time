'use client';
import { useState } from 'react';
import { useOnline } from '@cp-time/shared/session';
import { dateLabel, monthLabel } from '@cp-time/shared/dates';
import { decimal, duration, label } from '@cp-time/shared/format';
import {
  Avatar,
  Badge,
  Button,
  DataTable,
  Drawer,
  EmptyState,
  Pagination,
  Progress,
  Skeleton,
  StatusBadge,
  Tabs,
  type ColumnDef,
} from '@cp-time/ui';
import { Check, RotateCcw, RefreshCw } from 'lucide-react';
import { QueryError } from '../../components/api-error';
import { DecisionDialog, type Decision } from './decision-dialog';
import { useHistory, useReview, type Review, type Sheet } from './queries';

export function ReviewDrawer({
  id,
  onClose,
  initialTab = 'days',
}: {
  id: number;
  onClose: () => void;
  initialTab?: string;
}) {
  const [page, setPage] = useState(1);
  const [opener] = useState(() => document.activeElement);
  const [tab, setTab] = useState(initialTab);
  const query = useReview(id, page);
  const online = useOnline();
  const [decision, setDecision] = useState<Decision | null>(null);
  const data = query.data;
  return (
    <>
      <Drawer
        open
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          if (opener instanceof HTMLElement && opener.isConnected) opener.focus();
        }}
        title="Табель сотрудника"
        className="approval-drawer"
        onOpenChange={(open) => {
          if (!open && !decision) onClose();
        }}
        footer={
          data && !query.error ? (
            <div className="review-actions">
              <span className="muted">
                {!data.access.can_approve && !data.access.can_return
                  ? data.access.reason
                  : 'Решение по всему месячному табелю'}
              </span>
              <div>
                {data.access.can_return && (
                  <Button
                    variant="secondary"
                    disabled={!online || query.isFetching}
                    onClick={() => setDecision({ mode: 'return', items: [data.timesheet] })}
                  >
                    <RotateCcw size={16} />
                    Вернуть на доработку
                  </Button>
                )}
                {data.access.can_approve && (
                  <Button
                    disabled={!online || query.isFetching}
                    onClick={() => setDecision({ mode: 'approve', items: [data.timesheet] })}
                  >
                    <Check size={16} />
                    Согласовать
                  </Button>
                )}
              </div>
            </div>
          ) : undefined
        }
      >
        {query.isPending ? (
          <div className="stack" role="status" aria-label="Загрузка табеля">
            <Skeleton className="review-loading" />
            <Skeleton className="review-loading" />
          </div>
        ) : query.error ? (
          <QueryError error={query.error} retry={() => void query.refetch()} />
        ) : (
          <div className="stack-lg">
            <div className="review-person">
              <Avatar name={data!.timesheet.employee_name} />
              <div>
                <h2>{data!.timesheet.employee_name}</h2>
                <p className="muted">
                  № {data!.timesheet.personnel_number} · {monthLabel(data!.timesheet.month)}
                </p>
                <p className="muted">
                  {data!.department_names.join(' · ') || 'Нет назначения в этом месяце'}
                </p>
              </div>
            </div>
            <div className="review-status">
              <StatusBadge status={data!.timesheet.status} />
              <Button
                variant="ghost"
                disabled={!online || query.isFetching}
                onClick={() => void query.refetch()}
              >
                <RefreshCw size={15} />
                Обновить сведения
              </Button>
            </div>
            {data!.timesheet.status === 'RETURNED' && (
              <div className="return-note">
                <h3>Причина возврата</h3>
                <p>{data!.timesheet.return_reason}</p>
              </div>
            )}
            <div className="review-metrics">
              <section>
                <p>Фактическое время</p>
                <strong>{duration(data!.calculation.totals.actual_minutes)}</strong>
              </section>
              <section>
                <p>Приведено, мин</p>
                <strong>{decimal(data!.calculation.totals.weighted_minutes)}</strong>
              </section>
              <section>
                <p>Записей в табеле</p>
                <strong>{data!.entries.count}</strong>
              </section>
            </div>
            {data!.calculation.provisional && (
              <p className="approval-note warning">
                Приведённые значения предварительные: расчётные правила ещё не утверждены.
                Согласование табеля не утверждает эти правила.
              </p>
            )}
            <Tabs
              value={tab}
              onValueChange={setTab}
              tabs={[
                { value: 'days', label: 'По дням', content: <ReviewDays data={data!} /> },
                {
                  value: 'entries',
                  label: 'Записи',
                  content: (
                    <ReviewEntries
                      data={data!}
                      page={page}
                      setPage={setPage}
                      busy={query.isFetching}
                    />
                  ),
                },
                {
                  value: 'distribution',
                  label: 'Распределение',
                  content: <Distribution data={data!} />,
                },
                { value: 'history', label: 'История', content: <ReviewHistory id={id} /> },
              ]}
            />
          </div>
        )}
      </Drawer>
      {decision && (
        <DecisionDialog
          decision={decision}
          onClose={() => setDecision(null)}
          onSuccess={() => setPage(1)}
        />
      )}
    </>
  );
}
function ReviewDays({ data }: { data: Review }) {
  const columns: ColumnDef<Review['days'][number]>[] = [
    {
      accessorKey: 'work_date',
      header: 'День',
      cell: ({ row }) =>
        dateLabel(row.original.work_date, { day: 'numeric', month: 'short', weekday: 'short' }),
    },
    {
      accessorKey: 'total_minutes',
      header: 'Фактически',
      meta: { numeric: true },
      cell: ({ row }) => duration(row.original.total_minutes),
    },
    {
      accessorKey: 'weighted_minutes',
      header: 'Приведено, мин',
      meta: { numeric: true },
      cell: ({ row }) => decimal(row.original.weighted_minutes),
    },
    {
      id: 'norm',
      header: 'Норма дня',
      meta: { numeric: true },
      cell: ({ row }) =>
        row.original.norm_minutes === null ? 'Не задана' : duration(row.original.norm_minutes),
    },
    {
      id: 'warnings',
      header: 'Проверка',
      cell: ({ row }) =>
        row.original.warnings.length ? (
          <Badge tone="warning">
            {row.original.warnings.includes('schedule_not_set')
              ? 'Нет графика'
              : row.original.warnings.includes('above_norm')
                ? 'Выше нормы'
                : 'Ниже нормы'}
          </Badge>
        ) : (
          <Badge tone="success">По норме</Badge>
        ),
    },
  ];
  return (
    <section className="stack">
      <p className="muted">
        Дни, для которых вели учёт времени. Норма показана по дневному графику, норматив месяца не
        рассчитывается.
      </p>
      <DataTable
        data={data.days}
        columns={columns}
        rowId={(row) => row.work_date}
        label="Время по дням"
        emptyTitle="Дней с записями пока нет"
      />
    </section>
  );
}
function ReviewEntries({
  data,
  page,
  setPage,
  busy,
}: {
  data: Review;
  page: number;
  setPage: (page: number) => void;
  busy: boolean;
}) {
  return (
    <section className="stack" aria-label="Записи табеля">
      {data.entries.count === 0 ? (
        <EmptyState title="Записей пока нет" />
      ) : (
        <>
          <ol className="review-entries">
            {data.entries.results.map((entry) => (
              <li key={entry.id}>
                <div className="review-entry-heading">
                  <h3>{label(entry.labels, 'service_name')}</h3>
                  <strong>{duration(entry.duration_minutes)}</strong>
                </div>
                <p className="muted">
                  {dateLabel(entry.work_date, { day: 'numeric', month: 'long' })} ·{' '}
                  {label(entry.labels, 'concessionaire_name')}
                </p>
                <p className="muted">
                  {label(entry.labels, 'work_type_name', 'Вид работ')} ·{' '}
                  {label(entry.labels, 'rate_type_name', 'Тариф')}
                </p>
                {entry.comment ? (
                  <p className="review-comment">{entry.comment}</p>
                ) : (
                  <p className="muted">Без комментария</p>
                )}
              </li>
            ))}
          </ol>
          <Pagination
            page={page}
            pageSize={20}
            count={data.entries.count}
            onPageChange={setPage}
            busy={busy}
          />
        </>
      )}
    </section>
  );
}
function Distribution({ data }: { data: Review }) {
  return (
    <section className="stack">
      <p className="muted">Доли от полного приведённого итога месяца</p>
      {data.calculation.groups.length === 0 ? (
        <EmptyState title="Нет данных для распределения" />
      ) : (
        <ol className="review-distribution">
          {data.calculation.groups.map((group) => {
            const line = data.calculation.lines.find(
              (item) =>
                item.service_id === group.service_id &&
                item.concessionaire_id === group.concessionaire_id &&
                item.work_type_id === group.work_type_id,
            );
            return (
              <li key={`${group.service_id}-${group.concessionaire_id}-${group.work_type_id}`}>
                <div>
                  <h3>{label(line?.labels, 'service_name')}</h3>
                  <strong>{decimal(group.percent)}%</strong>
                </div>
                <p className="muted">
                  {label(line?.labels, 'concessionaire_name')} ·{' '}
                  {label(line?.labels, 'work_type_name', 'Вид работ')}
                </p>
                <Progress
                  label={`Доля ${label(line?.labels, 'service_name')}`}
                  value={Number(group.percent)}
                />
                <p className="muted">
                  {duration(group.actual_minutes)} фактически · {decimal(group.weighted_minutes)}{' '}
                  мин приведено
                </p>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}
const decisions: Record<string, string> = {
  ASSIGNED: 'Назначен согласующий',
  SUBMITTED: 'Отправлен на согласование',
  APPROVED: 'Согласован',
  RETURNED: 'Возвращён на доработку',
  CLOSED: 'Закрыт',
  REOPENED: 'Период открыт повторно',
};
function ReviewHistory({ id }: { id: number }) {
  const [page, setPage] = useState(1);
  const query = useHistory(id, page);
  return (
    <section className="stack">
      <h3>История изменений</h3>
      {query.isPending ? (
        <Skeleton className="review-loading" />
      ) : query.error ? (
        <QueryError error={query.error} retry={() => void query.refetch()} />
      ) : !query.data.results.length ? (
        <EmptyState title="Переходов пока нет" />
      ) : (
        <>
          <ol className="history-list">
            {query.data.results.map((item) => (
              <li key={item.id}>
                <h3>{decisions[item.decision] || 'Изменение табеля'}</h3>
                <p>{item.reason}</p>
                <StatusBadge status={item.after_status as Sheet['status']} />
                <p className="muted">
                  {new Intl.DateTimeFormat('ru-RU', {
                    dateStyle: 'medium',
                    timeStyle: 'short',
                    timeZone: 'Asia/Vladivostok',
                  }).format(new Date(item.created_at))}
                </p>
              </li>
            ))}
          </ol>
          <Pagination
            page={page}
            pageSize={20}
            count={query.data.count}
            onPageChange={setPage}
            busy={query.isFetching}
          />
        </>
      )}
    </section>
  );
}
