'use client';
import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api, type components } from '@cp-time/api-client';
import { Badge, Button, DataTable, Drawer, Pagination, Spinner, type ColumnDef } from '@cp-time/ui';
import { useUser } from '../../components/providers';
import { QueryError } from '../../components/api-error';
import { FormDialog, reasonField, type FormSpec } from './form-dialog';
type Rule = components['schemas']['Rule'];
const labels = { DRAFT: 'Предварительная', APPROVED: 'Утверждена', RETIRED: 'Архивная' };
const number = (value: string) =>
  new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 6 }).format(Number(value));
export function RulesPage() {
  const user = useUser();
  const admin = user.roles.includes('ADMIN');
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<number | null>(null);
  const [form, setForm] = useState<FormSpec | null>(null);
  const query = useQuery({
    queryKey: [user.id, 'rules', page],
    queryFn: async ({ signal }) => {
      const { data } = await api.GET('/api/v1/calculation-rules/', {
        signal,
        params: { query: { page, page_size: 20 } },
      });
      if (!data) throw new Error('Пустой ответ сервера');
      return data;
    },
  });
  const detail = useQuery({
    queryKey: [user.id, 'rule', selected],
    enabled: selected !== null,
    queryFn: async ({ signal }) => {
      const { data } = await api.GET('/api/v1/calculation-rules/{id}/', {
        signal,
        params: { path: { id: String(selected) } },
      });
      if (!data) throw new Error('Пустой ответ сервера');
      return data;
    },
  });
  const examples = useQuery({
    queryKey: [user.id, 'rule-examples', selected],
    enabled: selected !== null,
    queryFn: async ({ signal }) => {
      const { data } = await api.GET('/api/v1/calculation-rules/{id}/examples/', {
        signal,
        params: { path: { id: String(selected) } },
      });
      if (!data) throw new Error('Пустой ответ сервера');
      return data;
    },
  });
  const columns: ColumnDef<Rule>[] = [
    {
      id: 'version',
      header: 'Версия',
      cell: ({ row }) => (
        <Button variant="ghost" onClick={() => setSelected(row.original.id)}>
          {row.original.version}
        </Button>
      ),
    },
    {
      id: 'status',
      header: 'Статус',
      cell: ({ row }) => (
        <Badge tone={row.original.status === 'APPROVED' ? 'success' : 'neutral'}>
          {labels[row.original.status]}
        </Badge>
      ),
    },
    {
      id: 'approved',
      header: 'Утверждена',
      cell: ({ row }) =>
        row.original.approved_at
          ? new Intl.DateTimeFormat('ru-RU', {
              dateStyle: 'medium',
              timeStyle: 'short',
              timeZone: 'Asia/Vladivostok',
            }).format(new Date(row.original.approved_at))
          : '—',
    },
  ];
  const create = () =>
    setForm({
      title: 'Новая версия расчёта',
      description:
        'Коэффициенты сохраняются в отдельной версии. Существующие месяцы и снимки используют прежние правила. Новую версию можно выбрать при открытии следующего периода.',
      initial: {
        overtime_threshold_minutes: '120',
        regular_factor: '1',
        overtime_first_factor: '1.5',
        overtime_after_factor: '2',
        weekend_factor: '2',
      },
      fields: [
        {
          name: 'version',
          label: 'Код версии',
          required: true,
          maxLength: 80,
          pattern: '^[A-Z0-9][A-Z0-9_.-]*$',
          hint: 'Латинские заглавные буквы, цифры, точка, дефис или подчёркивание.',
        },
        { name: 'description', label: 'Описание', type: 'textarea', maxLength: 2000 },
        {
          name: 'overtime_threshold_minutes',
          label: 'Дневной порог сверхурочных, мин',
          type: 'number',
          required: true,
          min: 0,
          max: 1440,
          pattern: '^\\d+$',
        },
        ...[
          { name: 'regular_factor', label: 'Коэффициент обычной работы' },
          { name: 'overtime_first_factor', label: 'Сверхурочные до порога' },
          { name: 'overtime_after_factor', label: 'Сверхурочные после порога' },
          { name: 'weekend_factor', label: 'Выходные и праздники' },
        ].map((f) => ({
          ...f,
          type: 'number' as const,
          required: true,
          min: 0.000001,
          max: 100,
          hint: 'До 6 знаков после десятичной точки.',
        })),
        reasonField,
      ],
      submit: async (v) => {
        await api.POST('/api/v1/calculation-rules/', {
          body: {
            version: v.version!,
            description: v.description || '',
            overtime_threshold_minutes: Number(v.overtime_threshold_minutes),
            regular_factor: v.regular_factor!,
            overtime_first_factor: v.overtime_first_factor!,
            overtime_after_factor: v.overtime_after_factor!,
            weekend_factor: v.weekend_factor!,
            reason: v.reason || 'Новая операция',
          },
        });
      },
    });
  const rule = detail.data;
  const approve = () => {
    if (!rule) return;
    setForm({
      title: 'Утвердить расчётные правила',
      description: `Версия ${rule.version}. Утверждение разрешит закрытие использующих её месяцев при выполнении остальных условий.`,
      content: (
        <div className="approval-note">
          <p>
            Обычные часы × {number(rule.regular_factor)}. Первые {rule.overtime_threshold_minutes}{' '}
            минут сверхурочных за сотрудника/день × {number(rule.overtime_first_factor)}, оставшиеся
            × {number(rule.overtime_after_factor)}. Выходные и праздники ×{' '}
            {number(rule.weekend_factor)}.
          </p>
          <p>
            Тариф выбирается в записи; коэффициенты не перемножаются. Распределение пропорционально
            минутам, проценты до 0,01% с сохранением полной суммы.
          </p>
        </div>
      ),
      fields: [
        reasonField,
        {
          name: 'confirmed',
          label: 'Я проверил коэффициенты, распределение и округление и подтверждаю эту версию',
          type: 'checkbox',
          required: true,
        },
      ],
      submitLabel: 'Утвердить версию',
      submit: async (v) => {
        await api.POST('/api/v1/calculation-rules/{id}/approve/', {
          params: { path: { id: String(rule.id) } },
          body: { expected_config_hash: rule.config_hash, reason: v.reason || 'Новая операция' },
        });
      },
    });
  };
  return (
    <div className="stack-lg">
      <div className="page-heading">
        <div>
          <h1>Расчётные правила</h1>
          <p>Версии расчёта, примеры и явное утверждение.</p>
        </div>
        {admin && <Button onClick={create}>Создать версию</Button>}
      </div>
      <section className="panel">
        {query.error ? (
          <QueryError error={query.error} retry={() => void query.refetch()} />
        ) : (
          <>
            <DataTable
              label="Расчётные версии"
              columns={columns}
              data={query.data?.results || []}
              rowId={(r) => String(r.id)}
              loading={query.isPending}
              emptyTitle="Версий пока нет"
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
        title="Правила расчёта"
        bodyFocusable
        onOpenChange={(open) => {
          if (!open) setSelected(null);
        }}
      >
        {detail.isPending ? (
          <Spinner />
        ) : detail.error ? (
          <QueryError error={detail.error} retry={() => void detail.refetch()} />
        ) : (
          rule && (
            <div className="stack-lg">
              <h2 className="management-break">{rule.version}</h2>
              <Badge tone={rule.status === 'APPROVED' ? 'success' : 'neutral'}>
                {labels[rule.status]}
              </Badge>
              {rule.description && (
                <div>
                  <p className="muted">Описание при создании</p>
                  <p>{rule.description}</p>
                </div>
              )}
              <dl className="details">
                <dt>Обычная работа</dt>
                <dd>× {number(rule.regular_factor)}</dd>
                <dt>Дневной порог сверхурочных</dt>
                <dd>{rule.overtime_threshold_minutes} мин</dd>
                <dt>До порога</dt>
                <dd>× {number(rule.overtime_first_factor)}</dd>
                <dt>После порога</dt>
                <dd>× {number(rule.overtime_after_factor)}</dd>
                <dt>Выходные и праздники</dt>
                <dd>× {number(rule.weekend_factor)}</dd>
              </dl>
              <section className="stack">
                <h3>Как применяется версия</h3>
                <ul className="management-notes">
                  <li>
                    Порог считается суммарно по сотруднику за день, затем результат распределяется
                    между записями пропорционально фактическим минутам.
                  </li>
                  <li>
                    Тариф указан в записи. Календарный выходной сам по себе не меняет тариф;
                    коэффициенты не перемножаются.
                  </li>
                  <li>
                    Приведённые минуты сохраняются с точностью до 6 знаков. Остаток распределяется
                    по наибольшим дробным частям.
                  </li>
                  <li>
                    Проценты считаются от полного приведённого времени сотрудника до фильтров, до
                    двух знаков. Полная сумма — 100% при ненулевой базе.
                  </li>
                </ul>
              </section>
              <section className="stack">
                <h3>Примеры этой версии</h3>
                {examples.isPending ? (
                  <Spinner />
                ) : examples.error ? (
                  <QueryError error={examples.error} retry={() => void examples.refetch()} />
                ) : (
                  <div className="management-examples">
                    {examples.data.map((item) => (
                      <article key={item.label}>
                        <strong>{item.label}</strong>
                        <span>{number(item.weighted_hours)} приведённых ч</span>
                        {item.parts_hours.length > 1 && (
                          <small>По записям: {item.parts_hours.map(number).join(' + ')} ч</small>
                        )}
                      </article>
                    ))}
                  </div>
                )}
              </section>
              {rule.status === 'APPROVED' ? (
                <p className="approval-note">
                  Версия утверждена{' '}
                  {rule.approved_at
                    ? new Intl.DateTimeFormat('ru-RU', {
                        dateStyle: 'medium',
                        timeStyle: 'short',
                        timeZone: 'Asia/Vladivostok',
                      }).format(new Date(rule.approved_at))
                    : ''}
                  . Для изменения коэффициентов создайте новую версию.
                </p>
              ) : rule.status === 'RETIRED' ? (
                <p className="approval-note">
                  Версия архивная. Для новых месяцев выберите другую версию.
                </p>
              ) : (
                <p className="approval-note">
                  Эта версия предварительная. Закрытие месяца станет доступно после её утверждения и
                  согласования всех табелей.
                </p>
              )}
              {admin && rule.status === 'DRAFT' && (
                <Button
                  disabled={detail.isFetching || examples.isPending || !!examples.error}
                  onClick={approve}
                >
                  Утвердить правила
                </Button>
              )}
            </div>
          )
        )}
      </Drawer>
      {form && <FormDialog spec={form} onClose={() => setForm(null)} />}
    </div>
  );
}
