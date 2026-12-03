'use client';
import { useState } from 'react';
import { useOnline } from '@cp-time/shared/session';
import {
  Avatar,
  Badge,
  Button,
  Checkbox,
  DataTable,
  EmptyState,
  Input,
  MonthPicker,
  Pagination,
  Select,
  StatusBadge,
  Tabs,
  type ColumnDef,
} from '@cp-time/ui';
import { CheckCheck, ClipboardCheck, Search, X } from 'lucide-react';
import { useUser } from '../../components/providers';
import { QueryError } from '../../components/api-error';
import { currentMonth, useDebounce } from '../../lib/queries';
import { useQueue, type QueueItem, type QueueStatus } from './queries';
import { DecisionDialog, type Decision } from './decision-dialog';
import { ReviewDrawer } from './review-drawer';

export default function ApprovalsPage() {
  const user = useUser();
  if (!user.roles.some((role) => role === 'MANAGER' || role === 'ADMIN'))
    return (
      <EmptyState
        title="Согласования доступны руководителю"
        description="Для принятия решения нужны роль руководителя или администратора и явное назначение согласующим."
      />
    );
  return <Queue />;
}
function Queue() {
  const online = useOnline();
  const [month, setMonth] = useState(currentMonth);
  const [status, setStatus] = useState<QueueStatus>('PENDING_APPROVAL');
  const [search, setSearch] = useState('');
  const debounced = useDebounce(search);
  const [assigned, setAssigned] = useState(true);
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<QueueItem[]>([]);
  const [drawer, setDrawer] = useState<number | null>(null);
  const [decision, setDecision] = useState<Decision | null>(null);
  const query = useQueue({ month, status, search: debounced, assigned, page });
  const count = useQueue({
    month,
    status: 'PENDING_APPROVAL',
    search: debounced,
    assigned,
    page: 1,
    countOnly: true,
  });
  const reset = () => {
    setSelected([]);
    setPage(1);
  };
  const rows = query.data?.results ?? [];
  const eligible = rows.filter((row) => row.access.can_approve);
  const allChecked =
    eligible.length > 0 && eligible.every((row) => selected.some((item) => item.id === row.id));
  const changed = selected.some(
    (item) =>
      !rows.some(
        (row) => row.id === item.id && row.revision === item.revision && row.access.can_approve,
      ),
  );
  const columns: ColumnDef<QueueItem>[] = [
    {
      id: 'select',
      header: () => (
        <Checkbox
          aria-label="Выбрать все доступные табели на странице"
          disabled={!online || query.isFetching || !eligible.length}
          checked={allChecked ? true : selected.length ? 'indeterminate' : false}
          onCheckedChange={(value) => setSelected(value === true ? eligible : [])}
        />
      ),
      cell: ({ row }) => (
        <Checkbox
          aria-label={`Выбрать табель ${row.original.personnel_number}`}
          checked={selected.some((item) => item.id === row.original.id)}
          disabled={!online || query.isFetching || !row.original.access.can_approve}
          onCheckedChange={(value) =>
            setSelected((previous) =>
              value === true
                ? [...previous.filter((item) => item.id !== row.original.id), row.original]
                : previous.filter((item) => item.id !== row.original.id),
            )
          }
        />
      ),
    },
    {
      id: 'person',
      header: 'Сотрудник',
      cell: ({ row }) => (
        <Button className="person-cell" variant="ghost" onClick={() => setDrawer(row.original.id)}>
          <Avatar name={row.original.employee_name} />
          <span>
            {row.original.employee_name}
            <small>№ {row.original.personnel_number}</small>
          </span>
        </Button>
      ),
    },
    {
      id: 'department',
      header: 'Подразделения за месяц',
      cell: ({ row }) => (
        <span className="queue-departments">
          {row.original.department_names.join(' · ') || 'Нет назначения'}
        </span>
      ),
    },
    {
      id: 'status',
      header: 'Статус',
      cell: ({ row }) => <StatusBadge status={row.original.status} />,
    },
    {
      id: 'submitted',
      header: 'Отправлен',
      cell: ({ row }) =>
        row.original.submitted_at
          ? new Intl.DateTimeFormat('ru-RU', {
              day: '2-digit',
              month: 'short',
              timeZone: 'Asia/Vladivostok',
            }).format(new Date(row.original.submitted_at))
          : '—',
    },
  ];
  const table = (
    <section className="panel" aria-label="Очередь табелей">
      <div className="table-toolbar">
        <span className="muted">
          {query.data ? `Найдено: ${query.data.count}` : 'Загрузка табелей…'}
        </span>
        <span className="muted">{assigned ? 'Назначены вам' : 'Вся доступная область'}</span>
      </div>
      {query.error ? (
        <div className="panel-body">
          <QueryError error={query.error} retry={() => void query.refetch()} />
        </div>
      ) : (
        <>
          <DataTable
            data={rows}
            columns={columns}
            rowId={(row) => String(row.id)}
            label="Табели на согласование"
            loading={query.isPending}
            emptyTitle="Подходящих табелей нет"
            emptyDescription="Проверьте месяц, статус и поиск. Табель появится в очереди после отправки сотрудником."
          />
          <Pagination
            page={page}
            pageSize={20}
            count={query.data?.count ?? 0}
            onPageChange={(value) => {
              setSelected([]);
              setPage(value);
            }}
            busy={query.isFetching}
          />
        </>
      )}
    </section>
  );
  return (
    <div className="stack-lg">
      <header className="page-heading">
        <div>
          <p className="eyebrow">РАБОЧЕЕ ПРОСТРАНСТВО</p>
          <h1>Согласования</h1>
          <p>Проверьте рабочее время команды и примите решение по табелям.</p>
        </div>
        <div className="approval-attention">
          <ClipboardCheck size={20} />
          <span>Ожидают решения</span>
          <strong aria-label="Количество ожидающих табелей">{count.data?.count ?? '—'}</strong>
        </div>
      </header>
      <div className="approval-filters">
        <div className="period-control">
          <label htmlFor="approval-month">Отчётный месяц</label>
          <MonthPicker
            id="approval-month"
            value={month}
            onChange={(event) => {
              if (event.target.value) {
                setMonth(event.target.value);
                reset();
              }
            }}
          />
        </div>
        <div className="approval-scope">
          <label id="approval-scope-label">Показать</label>
          <Select
            label="Область очереди"
            value={assigned ? 'mine' : 'scope'}
            onValueChange={(value) => {
              setAssigned(value === 'mine');
              reset();
            }}
            options={[
              { value: 'mine', label: 'Назначенные мне' },
              { value: 'scope', label: 'Вся моя область' },
            ]}
          />
        </div>
        <div className="queue-search">
          <label htmlFor="approval-search">Сотрудник</label>
          <div className="search-field">
            <Search size={16} />
            <Input
              id="approval-search"
              placeholder="ФИО или табельный номер"
              value={search}
              onChange={(event) => {
                setSearch(event.target.value);
                reset();
              }}
            />
          </div>
        </div>
      </div>
      <Tabs
        value={status}
        onValueChange={(value) => {
          setStatus(value as QueueStatus);
          reset();
        }}
        tabs={[
          { value: 'PENDING_APPROVAL', label: 'На согласовании' },
          { value: 'APPROVED', label: 'Согласованные' },
          { value: 'RETURNED', label: 'Возвращённые' },
          { value: 'all', label: 'Все' },
        ].map((tab) => ({ ...tab, content: table }))}
      />
      {selected.length > 0 && (
        <div className="approval-selection" role="region" aria-label="Выбранные табели">
          <div>
            <Badge tone="info">Выбрано: {selected.length}</Badge>
            {changed && (
              <p role="status">Список изменился. Сбросьте выбор и проверьте табели заново.</p>
            )}
          </div>
          <div>
            <Button variant="ghost" onClick={() => setSelected([])} disabled={!!decision}>
              <X size={16} />
              Снять выбор
            </Button>
            <Button
              disabled={!online || query.isFetching || changed || !!query.error || !!decision}
              onClick={() => setDecision({ mode: 'bulk', items: [...selected] })}
            >
              <CheckCheck size={18} />
              Согласовать выбранные
            </Button>
          </div>
        </div>
      )}
      {drawer !== null && <ReviewDrawer key={drawer} id={drawer} onClose={() => setDrawer(null)} />}
      {decision && (
        <DecisionDialog
          decision={decision}
          onClose={() => setDecision(null)}
          onSuccess={() => setSelected([])}
        />
      )}
    </div>
  );
}
