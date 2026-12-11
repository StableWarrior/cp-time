'use client';
import { useState } from 'react';
import Link from 'next/link';
import { useQuery } from '@tanstack/react-query';
import { api, type components } from '@cp-time/api-client';
import {
  Avatar,
  Input,
  Button,
  DataTable,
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
  const [form, setForm] = useState<FormSpec | null>(null);
  const [search, setSearch] = useState('');
  const debounced = useDebounce(search);
  const [month, setMonth] = useState('');
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState('all');
  const [selected, setSelected] = useState<Sheet | null>(null);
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
  const columns: ColumnDef<Sheet>[] = [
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
    ...(user.roles.includes('ADMIN')
      ? [
          {
            id: 'approver',
            header: 'Согласующий',
            cell: ({ row }: { row: { original: Sheet } }) => (
              <div className="stack">
                <span>{row.original.approver_id ? 'Назначен' : 'Не назначен'}</span>
                {['DRAFT', 'RETURNED', 'PENDING_APPROVAL'].includes(row.original.status) && (
                  <Button
                    variant="secondary"
                    onClick={() => {
                      const sheet = row.original;
                      setForm({
                        title: 'Назначить согласующего',
                        description: `${sheet.employee_name} · ${monthLabel(sheet.month)}`,
                        fields: [
                          {
                            name: 'approver_id',
                            label: 'Согласующий',
                            type: 'lookup',
                            lookup: 'approvers',
                            sheetId: sheet.id,
                            required: true,
                          },
                          reasonField,
                        ],
                        submit: async (v) => {
                          await api.POST('/api/v1/timesheets/{id}/set-approver/', {
                            params: { path: { id: String(sheet.id) } },
                            body: {
                              approver_id: Number(v.approver_id),
                              expected_revision: sheet.revision,
                              reason: v.reason || 'Новая операция',
                            },
                          });
                        },
                      });
                    }}
                  >
                    Назначить
                  </Button>
                )}
              </div>
            ),
          },
        ]
      : []),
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
              data={query.data?.results ?? []}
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
      {form && <FormDialog spec={form} onClose={() => setForm(null)} />}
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
