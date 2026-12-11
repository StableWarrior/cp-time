'use client';
import { useState } from 'react';
import Link from 'next/link';
import { useQuery } from '@tanstack/react-query';
import { api, type components } from '@cp-time/api-client';
import { Badge, Button, DataTable, Drawer, Pagination, Spinner, type ColumnDef } from '@cp-time/ui';
import { useUser } from '../../components/providers';
import { QueryError } from '../../components/api-error';
import { currentMonth, monthLabel, usePeriods } from '../../lib/queries';
import { FormDialog, reasonField, type FormSpec } from './form-dialog';
type Period = components['schemas']['Period'];
const statusLabels: Record<string, string> = {
  DRAFT: 'Черновики',
  RETURNED: 'Возвращены',
  PENDING_APPROVAL: 'На согласовании',
  APPROVED: 'Согласованы',
  CLOSED: 'Закрыты',
};
export function PeriodsPage() {
  const user = useUser();
  const operator = user.roles.some((r) => r === 'ADMIN' || r === 'ACCOUNTANT');
  const [page, setPage] = useState(1);
  const query = usePeriods(page);
  const [selected, setSelected] = useState<number | null>(null);
  const [form, setForm] = useState<FormSpec | null>(null);
  const ready = useQuery({
    queryKey: [user.id, 'period-readiness', selected],
    enabled: operator && selected !== null,
    queryFn: async ({ signal }) => {
      const { data } = await api.GET('/api/v1/periods/{id}/readiness/', {
        signal,
        params: { path: { id: String(selected) } },
      });
      if (!data) throw new Error('Пустой ответ сервера');
      return data;
    },
  });
  const columns: ColumnDef<Period>[] = [
    {
      id: 'month',
      header: 'Месяц',
      cell: ({ row }) =>
        operator ? (
          <Button
            variant="ghost"
            className="capitalize"
            onClick={() => setSelected(row.original.id)}
          >
            {monthLabel(row.original.month)}
          </Button>
        ) : (
          <strong className="capitalize">{monthLabel(row.original.month)}</strong>
        ),
    },
    {
      id: 'status',
      header: 'Статус',
      cell: ({ row }) => (
        <Badge tone={row.original.status === 'CLOSED' ? 'neutral' : 'success'}>
          {row.original.status === 'CLOSED' ? 'Закрыт' : 'Открыт'}
        </Badge>
      ),
    },
    { accessorKey: 'revision', header: 'Версия', meta: { numeric: true } },
    {
      id: 'closed',
      header: 'Дата закрытия',
      cell: ({ row }) =>
        row.original.closed_at
          ? new Intl.DateTimeFormat('ru-RU', {
              dateStyle: 'medium',
              timeZone: 'Asia/Vladivostok',
            }).format(new Date(row.original.closed_at))
          : '—',
    },
  ];
  const create = () =>
    setForm({
      title: 'Открыть отчётный месяц',
      description: 'После открытия подготовьте состав табелей и назначьте согласующих.',
      initial: { month: currentMonth() },
      fields: [
        { name: 'month', label: 'Отчётный месяц', type: 'month', required: true },
        {
          name: 'calculation_rule_id',
          label: 'Версия расчёта',
          type: 'lookup',
          lookup: 'rules',
          required: true,
          hint: 'Предварительная версия позволяет ввод времени, но блокирует закрытие месяца до утверждения.',
        },
        reasonField,
      ],
      submit: async (v) => {
        await api.POST('/api/v1/periods/', {
          body: {
            month: `${v.month}-01`,
            calculation_rule_id: Number(v.calculation_rule_id),
            reason: v.reason || 'Новая операция',
          },
        });
      },
    });
  const action = (kind: 'prepare' | 'close' | 'reopen') => {
    const period = ready.data!.period;
    const text = {
      prepare: [
        'Подготовить состав табелей',
        'Будут созданы недостающие табели для всех сотрудников, чьё трудоустройство пересекает месяц.',
      ],
      close: [
        'Закрыть отчётный месяц',
        'Все табели должны быть согласованы. Сервер повторно проверит данные и сохранит неизменяемые снимки.',
      ],
      reopen: [
        'Повторно открыть месяц',
        'Табели вернутся на доработку. Предыдущие снимки сохранятся как заменённые; потребуется новое согласование.',
      ],
    };
    setForm({
      title: text[kind][0]!,
      description: `${monthLabel(period.month)}. ${text[kind][1]}`,
      fields: [
        reasonField,
        ...(kind === 'prepare'
          ? []
          : [
              {
                name: 'confirmed',
                label: 'Подтверждаю выполнение действия',
                type: 'checkbox' as const,
                required: true,
              },
            ]),
      ],
      submitLabel: text[kind][0]!,
      submit: async (v) => {
        const paths = {
          prepare: '/api/v1/periods/{id}/prepare/',
          close: '/api/v1/periods/{id}/close/',
          reopen: '/api/v1/periods/{id}/reopen/',
        } as const;
        await api.POST(paths[kind], {
          params: { path: { id: String(period.id) } },
          body: { expected_revision: period.revision, reason: v.reason || 'Новая операция' },
        });
      },
    });
  };
  return (
    <div className="stack-lg">
      <div className="page-heading">
        <div>
          <h1>Отчётные периоды</h1>
          <p>Открытие месяца, состав табелей и фиксация результатов.</p>
        </div>
        {user.roles.includes('ADMIN') && <Button onClick={create}>Открыть месяц</Button>}
      </div>
      <section className="panel">
        {query.error ? (
          <QueryError error={query.error} retry={() => void query.refetch()} />
        ) : (
          <>
            <DataTable
              label="Отчётные периоды"
              columns={columns}
              data={query.data?.results || []}
              rowId={(r) => String(r.id)}
              loading={query.isPending}
              emptyTitle="Периодов пока нет"
            />
            <Pagination
              page={page}
              pageSize={20}
              count={query.data?.count || 0}
              onPageChange={setPage}
              busy={query.isFetching}
            />
          </>
        )}
      </section>
      <Drawer
        open={selected !== null}
        title="Управление месяцем"
        onOpenChange={(open) => {
          if (!open) setSelected(null);
        }}
      >
        {ready.isPending ? (
          <Spinner />
        ) : ready.error ? (
          <QueryError error={ready.error} retry={() => void ready.refetch()} />
        ) : (
          ready.data && (
            <div className="stack-lg">
              <h2 className="capitalize">{monthLabel(ready.data.period.month)}</h2>
              <dl className="details">
                <dt>Состояние</dt>
                <dd>{ready.data.period.status === 'OPEN' ? 'Открыт' : 'Закрыт'}</dd>
                <dt>Версия расчёта</dt>
                <dd>{ready.data.rule.version}</dd>
                <dt>Статус правил</dt>
                <dd>{ready.data.rule.status === 'APPROVED' ? 'Утверждены' : 'Предварительные'}</dd>
                <dt>Сотрудников в составе</dt>
                <dd>{ready.data.expected_count}</dd>
                <dt>Табелей подготовлено</dt>
                <dd>{ready.data.prepared_count}</dd>
                <dt>Недостающих табелей</dt>
                <dd>{ready.data.missing_count}</dd>
                {Object.entries(ready.data.counts).map(([status, count]) => (
                  <div className="details-pair" key={status}>
                    <dt>{statusLabels[status] || status}</dt>
                    <dd>{count}</dd>
                  </div>
                ))}
              </dl>
              <Button variant="secondary" asChild>
                <Link href="/calculation-rules">Посмотреть расчётные правила</Link>
              </Button>
              {ready.data.period.status === 'OPEN' ? (
                <>
                  {ready.data.blockers.length > 0 ? (
                    <section className="approval-note">
                      <h3>Перед закрытием</h3>
                      <ul>
                        {ready.data.blockers.map((item) => (
                          <li key={item}>{item}</li>
                        ))}
                      </ul>
                    </section>
                  ) : (
                    <p className="approval-note">
                      Основные условия выполнены. При закрытии сервер дополнительно проверит
                      актуальность каждого согласования.
                    </p>
                  )}
                  <div className="management-actions">
                    <Button
                      variant="secondary"
                      disabled={ready.isFetching}
                      onClick={() => action('prepare')}
                    >
                      Подготовить состав
                    </Button>
                    <Button
                      disabled={ready.isFetching || ready.data.blockers.length > 0}
                      onClick={() => action('close')}
                    >
                      Закрыть месяц
                    </Button>
                  </div>
                </>
              ) : (
                <>
                  <p>
                    Результаты зафиксированы в снимках. Выгрузки закрытого месяца используют эти
                    данные.
                  </p>
                  {user.can_reopen_period ? (
                    <Button
                      variant="danger"
                      disabled={ready.isFetching}
                      onClick={() => action('reopen')}
                    >
                      Повторно открыть
                    </Button>
                  ) : (
                    <p className="muted">Для повторного открытия требуется отдельное право.</p>
                  )}
                </>
              )}
            </div>
          )
        )}
      </Drawer>
      {form && <FormDialog spec={form} onClose={() => setForm(null)} />}
    </div>
  );
}
