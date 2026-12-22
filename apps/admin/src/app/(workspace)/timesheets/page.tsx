'use client';
import { useState } from 'react';
import Link from 'next/link';
import { useQuery } from '@tanstack/react-query';
import { api, type components } from '@cp-time/api-client';
import { CheckCheck, X } from 'lucide-react';
import {
  Avatar,
  Badge,
  Button,
  Checkbox,
  DataTable,
  Input,
  Pagination,
  Select,
  StatusBadge,
  type ColumnDef,
} from '@cp-time/ui';
import { useUser } from '../../../components/providers';
import { QueryError } from '../../../components/api-error';
import { monthLabel, useDebounce } from '../../../lib/queries';
import { FormDialog, reasonField, type FormSpec } from '../../../features/management/form-dialog';
import { ReviewDrawer } from '../../../features/approvals/review-drawer';
type Sheet = components['schemas']['Timesheet'];

const APPROVABLE = ['DRAFT', 'RETURNED'];

const statuses = [
  { value: 'all', label: 'Все статусы' },
  { value: 'DRAFT', label: 'Черновик' },
  { value: 'PENDING_APPROVAL', label: 'На согласовании' },
  { value: 'APPROVED', label: 'Согласован' },
  { value: 'RETURNED', label: 'Возвращён' },
  { value: 'CLOSED', label: 'Закрыт' },
];

export default function TimesheetsPage() {
  const user = useUser();
  const isAdmin = user.roles.includes('ADMIN');
  const canApprove = isAdmin || user.roles.includes('MANAGER');
  const [form, setForm] = useState<FormSpec | null>(null);
  const [search, setSearch] = useState('');
  const debounced = useDebounce(search);
  const [month, setMonth] = useState('');
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState('all');
  const [selected, setSelected] = useState<Sheet | null>(null);
  const [checked, setChecked] = useState<Sheet[]>([]);

  const query = useQuery({
    queryKey: [user.id, 'timesheets', page, status, debounced, month],
    queryFn: async ({ signal }) => {
      const { data } = await api.GET('/api/v1/timesheets/', {
        signal,
        params: {
          query: {
            page,
            page_size: 20,
            search: debounced,
            ...(month ? { month: `${month}-01` } : {}),
            ...(status !== 'all' ? { status: status as Sheet['status'] } : {}),
          },
        },
      });
      if (!data) throw new Error('Пустой ответ сервера');
      return data;
    },
  });

  const rows = query.data?.results ?? [];
  const eligible = rows.filter((row) => APPROVABLE.includes(row.status));
  const picked = checked.filter((item) =>
    eligible.some((row) => row.id === item.id && row.revision === item.revision),
  );
  const allPicked = eligible.length > 0 && picked.length === eligible.length;

  const columns: ColumnDef<Sheet>[] = [
    ...(canApprove
      ? [
          {
            id: 'select',
            header: () => (
              <Checkbox
                aria-label="Выбрать все доступные табели на странице"
                disabled={query.isFetching || !eligible.length}
                checked={allPicked ? true : picked.length ? 'indeterminate' : false}
                onCheckedChange={(value) => setChecked(value === true ? eligible : [])}
              />
            ),
            cell: ({ row }: { row: { original: Sheet } }) => (
              <Checkbox
                aria-label={`Выбрать табель ${row.original.personnel_number}`}
                disabled={query.isFetching || !APPROVABLE.includes(row.original.status)}
                checked={picked.some((item) => item.id === row.original.id)}
                onCheckedChange={(value) =>
                  setChecked((previous) =>
                    value === true
                      ? [...previous.filter((item) => item.id !== row.original.id), row.original]
                      : previous.filter((item) => item.id !== row.original.id),
                  )
                }
              />
            ),
          },
        ]
      : []),
    {
      id: 'employee',
      header: 'Сотрудник',
      cell: ({ row }) => (
        <Button variant="ghost" className="person-cell" onClick={() => setSelected(row.original)}>
          <Avatar name={row.original.employee_name} />
          <span>
            {row.original.employee_name}
            <small>№ {row.original.personnel_number}</small>
          </span>
        </Button>
      ),
    },
    {
      accessorKey: 'month',
      header: 'Период',
      cell: ({ row }) => <span className="capitalize">{monthLabel(row.original.month)}</span>,
    },
    {
      id: 'status',
      header: 'Статус',
      cell: ({ row }) => <StatusBadge status={row.original.status} />,
    },
    { accessorKey: 'revision', header: 'Версия', meta: { numeric: true } },
  ];

  return (
    <div className="stack-lg">
      <div className="page-heading">
        <div>
          <h1>Табели сотрудников</h1>
          <p>Состояние табелей и история согласования.</p>
        </div>
        <Button variant="secondary" asChild>
          <Link href="/reports/monthly">Месячная матрица</Link>
        </Button>
      </div>

      <section className="panel">
        <div className="table-toolbar">
          <Input
            aria-label="Поиск табеля"
            placeholder="ФИО или табельный номер"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
          />
          <Input
            aria-label="Месяц табеля"
            type="month"
            value={month}
            onChange={(e) => {
              setMonth(e.target.value);
              setPage(1);
            }}
          />
          <div className="filter-select">
            <Select
              label="Статус табеля"
              value={status}
              onValueChange={(value) => {
                setStatus(value);
                setPage(1);
              }}
              options={statuses}
            />
          </div>
          {query.data && <span className="muted">Найдено: {query.data.count}</span>}
        </div>
        {query.error ? (
          <div className="panel-body">
            <QueryError
              error={query.error}
              retry={() => {
                void query.refetch();
              }}
            />
          </div>
        ) : (
          <>
            <DataTable
              data={rows}
              columns={columns}
              rowId={(row) => String(row.id)}
              label="Табели сотрудников"
              loading={query.isPending}
              emptyTitle="Табелей пока нет"
              emptyDescription="Табели появляются после подготовки периода или первой записи времени. Проверьте выбранный статус."
            />
            <Pagination
              page={page}
              pageSize={20}
              count={query.data?.count ?? 0}
              onPageChange={setPage}
              busy={query.isFetching}
            />
          </>
        )}
      </section>

      {picked.length > 0 && (
        <div className="approval-selection" role="region" aria-label="Выбранные табели">
          <div>
            <Badge tone="info">Выбрано: {picked.length}</Badge>
          </div>
          <div>
            <Button variant="ghost" onClick={() => setChecked([])}>
              <X size={16} />
              Снять выбор
            </Button>
            <Button
              disabled={query.isFetching || !!form}
              onClick={() =>
                setForm({
                  title: 'Согласовать выбранные табели',
                  description: `Выбрано табелей: ${picked.length}. После согласования записи нельзя править. Если хотя бы один табель согласовать нельзя (например, он пустой), не согласуется ни один.`,
                  fields: [reasonField],
                  submitLabel: 'Согласовать выбранные',
                  submit: async (v) => {
                    await api.POST('/api/v1/timesheets/bulk-approve-direct/', {
                      body: {
                        items: picked.map((item) => ({
                          id: item.id,
                          expected_revision: item.revision,
                        })),
                        reason: v.reason || 'Согласовано без отправки сотрудником',
                      },
                    });
                  },
                })
              }
            >
              <CheckCheck size={18} />
              Согласовать выбранные
            </Button>
          </div>
        </div>
      )}

      {form && (
        <FormDialog spec={form} onClose={() => setForm(null)} onSuccess={() => setChecked([])} />
      )}
      {selected && (
        <ReviewDrawer
          key={selected.id}
          id={selected.id}
          initialTab="history"
          onClose={() => setSelected(null)}
        />
      )}
    </div>
  );
}
