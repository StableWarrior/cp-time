import { EmptyState, Progress } from '@cp-time/ui';
import { ChartNoAxesColumnIncreasing } from 'lucide-react';
import { Loading, PageHeading, QueryError } from '../../components/common';
import { decimal, duration, label, usePreview } from '../../lib/data';
import { MonthControl, useSelectedMonth } from '../timesheet/month-control';

export function Component() {
  const { month, setParams } = useSelectedMonth();
  const query = usePreview(month);
  return (
    <div className="stack-lg">
      <PageHeading title="Статистика" subtitle="Как распределилось ваше рабочее время" />
      <MonthControl month={month} onChange={(value) => setParams({ month: value })} />
      {query.isPending ? (
        <Loading />
      ) : query.error ? (
        <QueryError error={query.error} retry={() => void query.refetch()} />
      ) : (
        <>
          <div className="month-totals">
            <section className="card">
              <p className="muted">Фактически</p>
              <strong>{duration(query.data.totals.actual_minutes)}</strong>
            </section>
            <section className="card">
              <p className="muted">Приведено, мин</p>
              <strong>{decimal(query.data.totals.weighted_minutes)}</strong>
            </section>
          </div>
          {query.data.provisional && (
            <p className="notice notice-warning">
              Предварительные данные. Расчётные правила ещё не утверждены.
            </p>
          )}
          <section className="card stack-lg">
            <div>
              <h2>Распределение времени</h2>
              <p className="muted">Доли от приведённого итога месяца</p>
            </div>
            {query.data.groups.length === 0 ? (
              <EmptyState
                icon={<ChartNoAxesColumnIncreasing size={26} />}
                title="Пока нечего сравнивать"
                description="После добавления времени здесь появится распределение по сервисам, концедентам и видам работ."
              />
            ) : (
              <div className="stat-list">
                {query.data.groups.map((group) => {
                  const line = query.data.lines.find(
                    (item) =>
                      item.service_id === group.service_id &&
                      item.concessionaire_id === group.concessionaire_id &&
                      item.work_type_id === group.work_type_id,
                  );
                  return (
                    <article
                      key={`${group.service_id}-${group.concessionaire_id}-${group.work_type_id}`}
                      className="stat-item"
                    >
                      <div>
                        <h3>{label(line?.labels, 'service_name')}</h3>
                        <strong>{decimal(group.percent)}%</strong>
                      </div>
                      <p className="muted">
                        {label(line?.labels, 'concessionaire_name')} ·{' '}
                        {label(line?.labels, 'work_type_name', 'Вид работ')}
                      </p>
                      <Progress
                        value={Number(group.percent)}
                        label={`Доля: ${label(line?.labels, 'service_name')}`}
                      />
                      <div className="stat-values">
                        <span>{duration(group.actual_minutes)} фактически</span>
                        <span>{decimal(group.weighted_minutes)} мин приведено</span>
                      </div>
                    </article>
                  );
                })}
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
