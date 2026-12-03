'use client';
import { useState } from 'react';
import Link from 'next/link';
import { useQuery } from '@tanstack/react-query';
import { api, type components } from '@cp-time/api-client';
import { useOnline } from '@cp-time/shared/session';
import {
  Badge,
  Button,
  DataTable,
  EmptyState,
  Input,
  Pagination,
  Select,
  Skeleton,
  type ColumnDef,
} from '@cp-time/ui';
import { RefreshCw, SlidersHorizontal, Table2 } from 'lucide-react';
import { useUser } from '../../components/providers';
import { QueryError } from '../../components/api-error';
import { currentMonth, useDebounce } from '../../lib/queries';
import { DirectoryFilter, type FilterOption } from './directory-filter';
import { ExportButton } from './export-button';

type Summary = components['schemas']['Summary'];
type Row = components['schemas']['SummaryRow'];
const initialFilters = {
  department_id: null,
  service_id: null,
  concessionaire_id: null,
  work_type_id: null,
  rate_type_id: null,
};
type FilterName = keyof typeof initialFilters;
function endOfMonth() {
  const month = currentMonth();
  return new Date(Date.UTC(Number(month.slice(0, 4)), Number(month.slice(5)), 0))
    .toISOString()
    .slice(0, 10);
}
const decimal = (value: string) => value.replace(/0+$/, '').replace(/\.$/, '').replace('.', ',');
export default function SummaryPage() {
  const user = useUser();
  if (!user.roles.some((role) => ['ADMIN', 'ACCOUNTANT', 'MANAGER'].includes(role)))
    return <EmptyState title="Свод доступен руководителю и бухгалтерии" />;
  return <SummaryContent />;
}
function SummaryContent() {
  const user = useUser();
  const online = useOnline();
  const [from, setFrom] = useState(() => `${currentMonth()}-01`);
  const [to, setTo] = useState(endOfMonth);
  const [search, setSearch] = useState('');
  const debounced = useDebounce(search);
  const [page, setPage] = useState(1);
  const [grouping, setGrouping] = useState<'base' | 'extended'>('base');
  const [more, setMore] = useState(false);
  const [filters, setFilters] = useState<Record<FilterName, FilterOption | null>>(initialFilters);
  const filterParams = Object.fromEntries(
    Object.entries(filters)
      .filter(([, value]) => value !== null)
      .map(([key, value]) => [key, value!.id]),
  );
  const rangeDays = (Date.parse(to) - Date.parse(from)) / 86_400_000;
  const valid = Boolean(from && to && rangeDays >= 0 && rangeDays <= 365);
  const query = useQuery({
    queryKey: [user.id, 'summary-report', from, to, debounced, filterParams, grouping, page],
    enabled: valid,
    queryFn: async ({ signal }) => {
      const { data } = await api.GET('/api/v1/reports/summary/', {
        signal,
        params: {
          query: {
            date_from: from,
            date_to: to,
            search: debounced,
            grouping,
            page,
            page_size: 10,
            ...filterParams,
          },
        },
      });
      if (!data) throw new Error('Пустой ответ сервера');
      return data;
    },
  });
  const choose = (key: FilterName) => (value: FilterOption | null) => {
    setFilters((previous) => ({ ...previous, [key]: value }));
    setPage(1);
  };
  return (
    <div className="stack-lg report-page">
      <header className="page-heading">
        <div>
          <p className="eyebrow">ПРИЛОЖЕНИЕ № 2</p>
          <h1>Свод за период</h1>
          <p>Фактическое и приведённое время по сотрудникам и направлениям.</p>
        </div>
        <div className="report-header-actions">
          <Button asChild variant="secondary">
            <Link href="/reports/monthly">
              <Table2 size={16} />
              Табель по дням
            </Link>
          </Button>
          <Button
            variant="secondary"
            disabled={!online || !valid || query.isFetching}
            onClick={() => void query.refetch()}
          >
            <RefreshCw size={16} />
            Обновить
          </Button>
        </div>
      </header>
      <section className="report-controls stack" aria-label="Параметры свода">
        <div className="report-main-filters">
          <div className="report-filter">
            <label htmlFor="summary-from">Начало периода</label>
            <Input
              id="summary-from"
              type="date"
              value={from}
              onChange={(e) => {
                setFrom(e.target.value);
                setPage(1);
              }}
            />
          </div>
          <div className="report-filter">
            <label htmlFor="summary-to">Конец периода</label>
            <Input
              id="summary-to"
              type="date"
              value={to}
              onChange={(e) => {
                setTo(e.target.value);
                setPage(1);
              }}
            />
          </div>
          <div className="report-filter">
            <label htmlFor="summary-search">Сотрудник</label>
            <Input
              id="summary-search"
              value={search}
              placeholder="ФИО или табельный номер"
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
            />
          </div>
          <DirectoryFilter
            kind="departments"
            title="Подразделение"
            value={filters.department_id}
            onChange={choose('department_id')}
          />
        </div>
        {!valid && (
          <p role="alert" className="approval-note">
            Выберите период от 1 до 366 дней: начало не позже окончания.
          </p>
        )}
        <div className="report-filter-actions">
          <Button variant="ghost" aria-expanded={more} onClick={() => setMore(!more)}>
            <SlidersHorizontal size={16} />
            Направления и тариф
          </Button>
          <Button
            variant="ghost"
            onClick={() => {
              setFilters(initialFilters);
              setSearch('');
              setPage(1);
            }}
          >
            Сбросить фильтры
          </Button>
        </div>
        {more && (
          <div className="report-extra-filters">
            <DirectoryFilter
              kind="services"
              title="Сервис / проект"
              value={filters.service_id}
              onChange={choose('service_id')}
              unallocated
            />
            <DirectoryFilter
              kind="concessionaires"
              title="Концедент"
              value={filters.concessionaire_id}
              onChange={choose('concessionaire_id')}
              unallocated
            />
            <DirectoryFilter
              kind="work_types"
              title="Вид работ"
              value={filters.work_type_id}
              onChange={choose('work_type_id')}
            />
            <DirectoryFilter
              kind="rate_types"
              title="Тариф"
              value={filters.rate_type_id}
              onChange={choose('rate_type_id')}
            />
          </div>
        )}
        <div className="summary-toolbar">
          <div className="report-filter">
            <span className="report-filter-label">Строки свода</span>
            <Select
              label="Группировка свода"
              value={grouping}
              options={[
                { value: 'base', label: 'Сервис и концедент' },
                { value: 'extended', label: 'Сервис, концедент и вид работ' },
              ]}
              onValueChange={(value) => {
                setGrouping(value as 'base' | 'extended');
                setPage(1);
              }}
            />
          </div>
          <ExportButton
            key={`${from}:${to}:${debounced}:${JSON.stringify(filterParams)}`}
            label="Скачать свод XLSX"
            disabled={
              !valid ||
              query.isPending ||
              query.isFetching ||
              Boolean(query.error) ||
              search !== debounced
            }
            body={{
              kind: 'summary',
              final: false,
              date_from: from,
              date_to: to,
              search: debounced,
              ...filterParams,
            }}
          />
        </div>
        <p className="muted summary-hint">
          В файл попадут все страницы выборки в форме «Приложение 2» официального образца.
        </p>
      </section>
      {valid &&
        (query.isPending ? (
          <Skeleton className="review-loading" />
        ) : query.error ? (
          <QueryError error={query.error} retry={() => void query.refetch()} />
        ) : (
          <>
            <section className="panel report-document" aria-busy={query.isFetching}>
              <header className="report-document-heading">
                <h2>Итоги всей выборки</h2>
                <Badge tone={query.data.preview || query.data.provisional ? 'warning' : 'success'}>
                  {query.data.preview || query.data.provisional
                    ? 'Предварительный отчёт'
                    : 'Снимки закрытых месяцев'}
                </Badge>
              </header>
              <div className="report-explanation">
                <p>
                  Фактическое время — ч:мм. Приведённые часы — десятичные:{' '}
                  <strong>1,5 = 1 ч 30 мин</strong>.
                </p>
                <p className="muted">
                  Доля каждой строки рассчитана от полного приведённого времени сотрудника за
                  выбранные даты. Фильтры по направлениям и тарифу не меняют эту базу.
                </p>
                {query.data.provisional && (
                  <p className="approval-note">
                    Правила расчёта пока не утверждены. Приведённые часы и доли доступны для
                    предварительной проверки.
                  </p>
                )}
                <p className="muted">
                  Источник:{' '}
                  {query.data.source === 'snapshot'
                    ? 'снимки закрытых месяцев'
                    : query.data.source === 'mixed'
                      ? 'снимки закрытых месяцев и текущие записи открытых месяцев'
                      : 'текущие записи открытых месяцев'}
                  .
                </p>
              </div>
              <div className="summary-metrics">
                <div>
                  <span>Фактически, ч:мм</span>
                  <strong aria-label="Фактический итог свода">
                    {query.data.totals.actual_hours}
                  </strong>
                </div>
                <div>
                  <span>Приведённые часы</span>
                  <strong aria-label="Приведённый итог свода">
                    {decimal(query.data.totals.weighted_hours)}
                  </strong>
                </div>
                <div>
                  <span>Сотрудников</span>
                  <strong>{query.data.count}</strong>
                </div>
              </div>
            </section>
            <div className="stack-lg">
              {query.data.employees.length === 0 ? (
                <EmptyState
                  title="Подходящих данных нет"
                  description="Измените период или фильтры. Пустой отчёт также можно скачать."
                />
              ) : (
                query.data.employees.map((employee) => (
                  <EmployeeSummary
                    key={employee.employee_id}
                    employee={employee}
                    extended={grouping === 'extended'}
                  />
                ))
              )}
            </div>
            <Pagination
              page={page}
              pageSize={10}
              count={query.data.count}
              onPageChange={setPage}
              busy={query.isFetching}
            />
            <Breakdowns data={query.data} />
            <p className="report-footnote">
              Данные сформированы{' '}
              {new Intl.DateTimeFormat('ru-RU', {
                dateStyle: 'short',
                timeStyle: 'short',
                timeZone: 'Asia/Vladivostok',
              }).format(new Date(query.data.generated_at))}
              . Приведённые часы показаны с точностью до 6 знаков.
            </p>
          </>
        ))}
    </div>
  );
}
function EmployeeSummary({
  employee,
  extended,
}: {
  employee: Summary['employees'][number];
  extended: boolean;
}) {
  const columns: ColumnDef<Row>[] = [
    {
      accessorKey: 'position_name',
      header: 'Должность / отдел',
      cell: ({ row }) => (
        <span className="summary-dimension">
          {row.original.position_name}
          <small>{row.original.department_name}</small>
        </span>
      ),
    },
    {
      accessorKey: 'service_name',
      header: 'Сервис',
      cell: ({ row }) => <span className="summary-dimension">{row.original.service_name}</span>,
    },
    {
      accessorKey: 'concessionaire_name',
      header: 'Концедент',
      cell: ({ row }) => (
        <span className="summary-dimension">{row.original.concessionaire_name}</span>
      ),
    },
    ...(extended
      ? [
          {
            accessorKey: 'work_type_name',
            header: 'Вид работ',
            cell: ({ row }: { row: { original: Row } }) => (
              <span className="summary-dimension">{row.original.work_type_name}</span>
            ),
          },
        ]
      : []),
    { accessorKey: 'actual_hours', header: 'Фактически, ч:мм', meta: { numeric: true } },
    {
      accessorKey: 'weighted_hours',
      header: 'Приведённые часы',
      meta: { numeric: true },
      cell: ({ row }) => decimal(row.original.weighted_hours),
    },
    {
      accessorKey: 'percent',
      header: 'Доля, %',
      meta: { numeric: true },
      cell: ({ row }) => row.original.percent.replace('.', ','),
    },
  ];
  return (
    <section className="panel summary-employee" aria-label={`Свод ${employee.personnel_number}`}>
      <header>
        <h2>{employee.employee_name}</h2>
        <p>
          № {employee.personnel_number} · База доли:{' '}
          <strong>{decimal(employee.denominator.weighted_hours)} приведённых ч</strong> за весь
          период
        </p>
      </header>
      <DataTable
        label={`Направления ${employee.personnel_number}`}
        data={employee.rows}
        columns={columns}
        rowId={(row) => row.id}
        emptyTitle="За выбранные даты записей нет"
      />
      <div className="summary-employee-total">
        <span>Итого по фильтрам</span>
        <strong>{employee.selected.actual_hours} ч:мм фактически</strong>
        <strong>{decimal(employee.selected.weighted_hours)} приведённых ч</strong>
        <strong>{employee.selected_percent.replace('.', ',')} %</strong>
      </div>
    </section>
  );
}
function Breakdowns({ data }: { data: Summary }) {
  const [dimension, setDimension] = useState('service');
  type Item = components['schemas']['SummaryBreakdown'];
  const columns: ColumnDef<Item>[] = [
    {
      accessorKey: 'name',
      header: 'Направление',
      cell: ({ row }) => <span className="summary-dimension">{row.original.name}</span>,
    },
    { accessorKey: 'actual_hours', header: 'Фактически, ч:мм', meta: { numeric: true } },
    {
      accessorKey: 'weighted_hours',
      header: 'Приведённые часы',
      meta: { numeric: true },
      cell: ({ row }) => decimal(row.original.weighted_hours),
    },
    {
      accessorKey: 'percent',
      header: 'Доля общей базы, %',
      meta: { numeric: true },
      cell: ({ row }) => row.original.percent.replace('.', ','),
    },
  ];
  return (
    <section className="panel summary-employee">
      <header className="summary-toolbar">
        <div>
          <h2>Распределение времени</h2>
          <p>
            Общая база до фильтров направлений: {decimal(data.denominator.weighted_hours)}{' '}
            приведённых ч.
          </p>
        </div>
        <Select
          label="Разрез распределения"
          value={dimension}
          onValueChange={setDimension}
          options={[
            { value: 'service', label: 'Сервисы' },
            { value: 'department', label: 'Подразделения' },
            { value: 'concessionaire', label: 'Концеденты' },
            { value: 'work_type', label: 'Виды работ' },
          ]}
        />
      </header>
      <DataTable
        label="Распределение времени"
        data={data.breakdowns[dimension] || []}
        columns={columns}
        rowId={(row) => String(row.id)}
        emptyTitle="Распределять пока нечего"
      />
    </section>
  );
}
