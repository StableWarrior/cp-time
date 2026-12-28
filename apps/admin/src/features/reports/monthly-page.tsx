'use client';
import { useState } from 'react';
import Link from 'next/link';
import { useQuery } from '@tanstack/react-query';
import { api } from '@cp-time/api-client';
import { useOnline } from '@cp-time/shared/session';
import {
  Button,
  EmptyState,
  Input,
  MonthPicker,
  Pagination,
  Select,
  Skeleton,
  Badge,
} from '@cp-time/ui';
import { CheckCheck, List, RefreshCw, Search, SlidersHorizontal, X } from 'lucide-react';
import { useUser } from '../../components/providers';
import { QueryError } from '../../components/api-error';
import { currentMonth, monthLabel, useDebounce } from '../../lib/queries';
import { DirectoryFilter, type FilterOption } from './directory-filter';
import { FormDialog, reasonField, type FormSpec } from '../management/form-dialog';
import { APPROVABLE, ReportMatrix } from './matrix';
import { ReportDayDrawer } from './day-drawer';
import { ExportButton } from './export-button';
import type { CellSelection, MonthlyReport, ReportGroup } from './types';
const initialFilters = {
  department_id: null,
  service_id: null,
  concessionaire_id: null,
  work_type_id: null,
  rate_type_id: null,
};
type FilterName = keyof typeof initialFilters;
const statuses = [
  { value: 'all', label: 'Все статусы' },
  { value: 'DRAFT', label: 'Черновик' },
  { value: 'PENDING_APPROVAL', label: 'На согласовании' },
  { value: 'APPROVED', label: 'Согласован' },
  { value: 'RETURNED', label: 'Возвращён' },
  { value: 'CLOSED', label: 'Закрыт' },
];
export default function MonthlyReportPage() {
  const user = useUser();
  if (!user.roles.some((role) => ['ADMIN', 'ACCOUNTANT', 'MANAGER'].includes(role)))
    return <EmptyState title="Отчёт доступен руководителю и бухгалтерии" />;
  return <MonthlyReportContent />;
}
function MonthlyReportContent() {
  const user = useUser();
  const online = useOnline();
  const [month, setMonth] = useState(currentMonth);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState('');
  const debounced = useDebounce(search);
  const [status, setStatus] = useState('all');
  const [filters, setFilters] = useState<Record<FilterName, FilterOption | null>>(initialFilters);
  const [more, setMore] = useState(false);
  const [selection, setSelection] = useState<CellSelection | null>(null);
  const [checked, setChecked] = useState<ReportGroup[]>([]);
  const [form, setForm] = useState<FormSpec | null>(null);
  const canApprove = user.roles.some((role) => role === 'ADMIN' || role === 'MANAGER');
  const filterParams = Object.fromEntries(
    Object.entries(filters)
      .filter(([, value]) => value !== null)
      .map(([key, value]) => [key, value!.id]),
  );
  const query = useQuery({
    queryKey: [user.id, 'monthly-report', month, debounced, status, filterParams, page],
    queryFn: async ({ signal }) => {
      const { data } = await api.GET('/api/v1/reports/monthly/', {
        signal,
        params: {
          query: {
            month: `${month}-01`,
            search: debounced,
            page,
            page_size: 10,
            ...filterParams,
            ...(status === 'all' ? {} : { status: status as ReportGroup['status'] }),
          },
        },
      });
      if (!data) throw new Error('Пустой ответ сервера');
      return data;
    },
  });
  // В выбор попадают только табели текущей страницы с актуальной версией.
  const picked = canApprove
    ? checked.filter((item) =>
        query.data?.groups.some(
          (group) =>
            group.timesheet_id === item.timesheet_id &&
            group.revision === item.revision &&
            APPROVABLE.includes(group.status),
        ),
      )
    : [];
  const choose = (key: FilterName) => (value: FilterOption | null) => {
    setFilters((previous) => ({ ...previous, [key]: value }));
    setPage(1);
  };
  return (
    <div className="stack-lg report-page">
      <header className="page-heading">
        <div>
          <p className="eyebrow">ПРИЛОЖЕНИЕ № 1</p>
          <h1>Месячный отчёт</h1>
          <p>Фактическое рабочее время по дням, сотрудникам и направлениям.</p>
        </div>
        <div className="report-header-actions">
          <Button asChild variant="secondary">
            <Link href="/reports/summary">Свод за период</Link>
          </Button>
          <Button asChild variant="secondary">
            <Link href="/timesheets">
              <List size={16} />
              Список табелей
            </Link>
          </Button>
          <Button
            variant="secondary"
            disabled={!online || query.isFetching}
            onClick={() => void query.refetch()}
          >
            <RefreshCw size={16} />
            Обновить
          </Button>
        </div>
      </header>
      <section className="report-controls stack" aria-label="Параметры отчёта">
        <div className="report-main-filters">
          <div className="report-filter">
            <label htmlFor="report-month">Отчётный месяц</label>
            <MonthPicker
              id="report-month"
              value={month}
              onChange={(event) => {
                if (event.target.value) {
                  setMonth(event.target.value);
                  setPage(1);
                }
              }}
            />
          </div>
          <div className="report-filter">
            <label htmlFor="report-search">Сотрудник</label>
            <div className="search-field">
              <Search size={16} />
              <Input
                id="report-search"
                placeholder="ФИО или табельный номер"
                value={search}
                onChange={(event) => {
                  setSearch(event.target.value);
                  setPage(1);
                }}
              />
            </div>
          </div>
          <DirectoryFilter
            kind="departments"
            title="Подразделение"
            value={filters.department_id}
            onChange={choose('department_id')}
          />
          <div className="report-filter">
            <span className="report-filter-label">Статус</span>
            <Select
              label="Статус табелей в отчёте"
              value={status}
              options={statuses}
              onValueChange={(value) => {
                setStatus(value);
                setPage(1);
              }}
            />
          </div>
        </div>
        <div className="report-filter-actions">
          <Button variant="ghost" aria-expanded={more} onClick={() => setMore((value) => !value)}>
            <SlidersHorizontal size={16} />
            Направления и тариф
          </Button>
          <Button
            variant="ghost"
            onClick={() => {
              setFilters(initialFilters);
              setSearch('');
              setStatus('all');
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
          <p className="muted summary-hint">
            Выгрузка включает все страницы с выбранными фильтрами. В файле для 1С проценты считаются
            от полного времени сотрудника; при фильтрах сумма может быть меньше 100%.
          </p>
          {(
            [
              { kind: 'bundle', label: 'Табель и свод XLSX' },
              { kind: 'one_c', label: 'Для 1С XLSX' },
            ] as const
          ).map(({ kind, label }) => (
            <ExportButton
              key={`${kind}:${month}:${debounced}:${status}:${JSON.stringify(filterParams)}`}
              label={label}
              variant={kind === 'one_c' ? 'secondary' : 'primary'}
              disabled={
                query.isPending || query.isFetching || Boolean(query.error) || search !== debounced
              }
              body={{
                kind,
                final: false,
                month: `${month}-01`,
                search: debounced,
                ...filterParams,
                ...(status === 'all' ? {} : { status: status as ReportGroup['status'] }),
              }}
            />
          ))}
        </div>
      </section>
      {query.isPending ? (
        <div role="status" aria-label="Формирование отчёта" className="stack">
          <Skeleton className="review-loading" />
          <Skeleton className="review-loading" />
        </div>
      ) : query.error ? (
        <QueryError error={query.error} retry={() => void query.refetch()} />
      ) : (
        <section className="panel report-document" aria-busy={query.isFetching}>
          <header className="report-document-heading">
            <div>
              <h2>{query.data.title}</h2>
              <p className="capitalize muted">{monthLabel(query.data.month)}</p>
            </div>
            <Badge tone={query.data.preview ? 'warning' : 'success'}>
              {query.data.preview ? 'Предварительный отчёт' : 'Снимок закрытого месяца'}
            </Badge>
          </header>
          <div className="report-explanation">
            <p>
              Фактические часы и минуты: <strong>1:30 = 1 ч 30 мин</strong>. Приведённое время и
              коэффициенты в этой форме не используются.
            </p>
            <p className="muted">
              Суббота и воскресенье выделены фоном. «—» означает отсутствие записей; нулевой итог —
              «0:00».
            </p>
            {query.data.period_id === null ? (
              <p className="approval-note">
                Период ещё не открыт. Данные появятся после подготовки табелей.
              </p>
            ) : query.data.preview ? (
              <p className="muted">
                Открытый месяц: сведения могут измениться после правок и согласования.
              </p>
            ) : (
              <p className="muted">
                Сведения зафиксированы при закрытии. Исторические названия сохранены.
              </p>
            )}
          </div>
          <ReportTotals data={query.data} />
          <ReportMatrix
            key={`${query.data.input_hash}:${page}`}
            data={query.data}
            onCell={setSelection}
            approval={canApprove ? { picked, onChange: setChecked } : undefined}
          />
          <div className="report-page-total">
            <span>Итого на странице</span>
            <strong>{query.data.page_total.hours} ч:мм</strong>
          </div>
          <Pagination
            page={page}
            pageSize={10}
            count={query.data.count}
            onPageChange={setPage}
            busy={query.isFetching}
          />
          <p className="report-footnote">
            Пагинация по сотрудникам. Данные сформированы{' '}
            {new Intl.DateTimeFormat('ru-RU', {
              dateStyle: 'short',
              timeStyle: 'short',
              timeZone: 'Asia/Vladivostok',
            }).format(new Date(query.data.generated_at))}
            .
          </p>
        </section>
      )}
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
                          id: item.timesheet_id,
                          expected_revision: item.revision,
                        })),
                        reason: v.reason || 'Согласовано из месячного отчёта',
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
      {selection && (
        <ReportDayDrawer
          key={`${selection.group.id}:${selection.row?.id}:${selection.day.date}`}
          selection={selection}
          onClose={() => setSelection(null)}
        />
      )}
    </div>
  );
}
function ReportTotals({ data }: { data: MonthlyReport }) {
  return (
    <div className="report-totals">
      <div className="report-total-line">
        <span>Фактическое время всей выборки</span>
        <strong aria-label="Итог всего отчёта">
          {data.total.hours}
          <small> ч:мм</small>
        </strong>
        <span className="muted">Сотрудников: {data.count}</span>
      </div>
      {data.count > 0 && (
        <details>
          <summary>Итоги по сотрудникам и подразделениям</summary>
          <div className="report-subtotals">
            <section>
              <h3>Подразделения</h3>
              <ul>
                {data.department_totals.map((item) => (
                  <li key={item.id}>
                    <span>{item.name}</span>
                    <strong>{item.total.hours}</strong>
                  </li>
                ))}
              </ul>
            </section>
            <section>
              <h3>Сотрудники · все страницы</h3>
              <ul>
                {data.employee_totals.map((item) => (
                  <li key={item.id}>
                    <span>
                      {item.name}
                      <small>№ {item.personnel_number}</small>
                    </span>
                    <strong>{item.total.hours}</strong>
                  </li>
                ))}
              </ul>
            </section>
          </div>
        </details>
      )}
    </div>
  );
}
