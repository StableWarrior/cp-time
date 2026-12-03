'use client';
import { useState } from 'react';
import Link from 'next/link';
import { useQuery } from '@tanstack/react-query';
import { api } from '@cp-time/api-client';
import { Badge, MonthPicker, Skeleton, EmptyState } from '@cp-time/ui';
import {
  Users,
  FileClock,
  Clock3,
  RotateCcw,
  ArrowUpRight,
  CalendarDays,
  Check,
} from 'lucide-react';
import { useUser } from '../../components/providers';
import { QueryError } from '../../components/api-error';
import { currentMonth, monthLabel, usePeriods } from '../../lib/queries';
export default function Overview() {
  const user = useUser();
  const [month, setMonth] = useState(currentMonth);
  const periods = usePeriods(1, month);
  const period = periods.data?.results?.[0];
  const counts = useQuery({
    queryKey: [user.id, 'overview', period?.id],
    enabled: periods.isSuccess,
    queryFn: async ({ signal }) => {
      const employees = await api.GET('/api/v1/employees/', {
        signal,
        params: { query: { page_size: 1, is_active: true } },
      });
      if (!period)
        return {
          employees: employees.data?.count ?? 0,
          total: null,
          pending: null,
          returned: null,
        };
      const [all, pending, returned] = await Promise.all([
        api.GET('/api/v1/timesheets/', {
          signal,
          params: { query: { page_size: 1, period_id: period.id } },
        }),
        api.GET('/api/v1/timesheets/', {
          signal,
          params: { query: { page_size: 1, period_id: period.id, status: 'PENDING_APPROVAL' } },
        }),
        api.GET('/api/v1/timesheets/', {
          signal,
          params: { query: { page_size: 1, period_id: period.id, status: 'RETURNED' } },
        }),
      ]);
      return {
        employees: employees.data?.count ?? 0,
        total: all.data?.count ?? 0,
        pending: pending.data?.count ?? 0,
        returned: returned.data?.count ?? 0,
      };
    },
  });
  const error = periods.error || counts.error;
  const metrics = [
    {
      label: 'Активные сотрудники',
      value: counts.data?.employees,
      caption: 'В вашей области доступа',
      Icon: Users,
      href: '/employees',
    },
    {
      label: 'Табели за месяц',
      value: counts.data?.total,
      caption: 'Все статусы',
      Icon: FileClock,
      href: '/timesheets',
    },
    {
      label: 'На согласовании',
      value: counts.data?.pending,
      caption: 'Ожидают решения',
      Icon: Clock3,
      href: '/timesheets',
    },
    {
      label: 'Возвращены',
      value: counts.data?.returned,
      caption: 'Нуждаются в доработке',
      Icon: RotateCcw,
      href: '/timesheets',
    },
  ];
  return (
    <div className="stack-lg">
      <div className="page-heading">
        <div>
          <p className="eyebrow">РАБОЧЕЕ ПРОСТРАНСТВО</p>
          <h1>Обзор</h1>
          <p>Табели и сотрудники в вашей области ответственности.</p>
        </div>
        <div className="period-control">
          <label htmlFor="overview-month">Отчётный месяц</label>
          <MonthPicker
            id="overview-month"
            value={month}
            onChange={(event) => {
              if (event.target.value) setMonth(event.target.value);
            }}
          />
        </div>
      </div>
      {error && (
        <QueryError
          error={error}
          retry={() => {
            void periods.refetch();
            void counts.refetch();
          }}
        />
      )}
      <div className="metrics-grid">
        {metrics.map((metric) => (
          <Link href={metric.href} className="metric-card" key={metric.label}>
            <div>
              <span>{metric.label}</span>
              <metric.Icon size={18} />
            </div>
            {counts.isPending ? (
              <Skeleton className="metric-loading" />
            ) : (
              <strong>{metric.value ?? '—'}</strong>
            )}
            <p>
              {metric.caption}
              <ArrowUpRight size={14} />
            </p>
          </Link>
        ))}
      </div>
      <section className="panel">
        <div className="panel-heading">
          <div>
            <h2>Отчётный период</h2>
            <p className="muted capitalize">{monthLabel(month)}</p>
          </div>
          {period && (
            <Badge tone={period.status === 'CLOSED' ? 'neutral' : 'success'}>
              {period.status === 'CLOSED' ? 'Закрыт' : 'Открыт'}
            </Badge>
          )}
        </div>
        {periods.isPending ? (
          <div className="panel-body stack">
            <Skeleton />
            <Skeleton />
          </div>
        ) : period ? (
          <div className="period-summary">
            <div className="period-symbol">
              <CalendarDays size={28} />
            </div>
            <div>
              <h3>
                {period.status === 'CLOSED'
                  ? 'Данные периода зафиксированы'
                  : 'Период открыт для работы'}
              </h3>
              <p>
                {period.status === 'CLOSED'
                  ? 'Согласованные табели сохранены в неизменяемых снимках.'
                  : 'Сотрудники заполняют табели, согласующие проверяют их перед закрытием.'}
              </p>
            </div>
            <Link className="ui-button ui-button-secondary" href="/timesheets">
              Открыть табели
              <ArrowUpRight size={16} />
            </Link>
          </div>
        ) : (
          <EmptyState
            title="Период ещё не открыт"
            description="После открытия месяца администратором здесь появится состояние табелей."
            icon={<CalendarDays size={28} />}
          />
        )}
      </section>
      <div className="overview-bottom">
        <section className="panel quick-links">
          <h2>Быстрый переход</h2>
          <Link href="/timesheets">
            <FileClock size={20} />
            <div>
              <strong>Табели сотрудников</strong>
              <p>Статусы и история согласования</p>
            </div>
            <ArrowUpRight size={16} />
          </Link>
          <Link href="/employees">
            <Users size={20} />
            <div>
              <strong>Сотрудники</strong>
              <p>Контакт с командой и кадровые сведения</p>
            </div>
            <ArrowUpRight size={16} />
          </Link>
        </section>
        <section className="overview-note">
          <Check size={20} />
          <h2>Единый порядок учёта</h2>
          <p>
            Заполнение, согласование и закрытие месяца — последовательные шаги. Изменения
            сохраняются в истории табеля.
          </p>
          <div className="process-steps">
            <span>Черновик</span>
            <span>Согласование</span>
            <span>Закрытие</span>
          </div>
        </section>
      </div>
    </div>
  );
}
