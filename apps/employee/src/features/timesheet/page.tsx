import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api } from '@cp-time/api-client';
import { useOnline } from '@cp-time/shared/session';
import { dateLabel, monthLabel, isISODate } from '@cp-time/shared/dates';
import { BottomSheet, Button, Dialog, StatusBadge, toast } from '@cp-time/ui';
import { LockKeyhole } from 'lucide-react';
import { Loading, PageHeading, QueryError } from '../../components/common';
import { decimal, duration, refreshWork, useMonth, usePreview, type Sheet } from '../../lib/data';
import { DayWork } from '../today/day-work';
import { MonthCalendar } from './calendar';
import { MonthControl, useSelectedMonth } from './month-control';

export function Component() {
  const { month, params, setParams } = useSelectedMonth();
  const selected = params.get('day');
  const day = isISODate(selected) && selected.startsWith(month.slice(0, 7)) ? selected : null;
  const query = useMonth(month);
  const preview = usePreview(month);
  // const online = useOnline(); // нужно для блока отправки на согласование (см. TODO ниже)
  const [submit, setSubmit] = useState<Sheet | null>(null);
  const sheet = query.data?.sheet;
  const editable =
    sheet &&
    ['DRAFT', 'RETURNED'].includes(sheet.status) &&
    query.data?.period?.status !== 'CLOSED';
  return (
    <div className="stack-lg">
      <PageHeading title="Мой табель" subtitle="Время за месяц и согласование" />
      <MonthControl month={month} onChange={(value) => setParams({ month: value })} />
      {query.isPending ? (
        <Loading />
      ) : query.error ? (
        <QueryError error={query.error} retry={() => void query.refetch()} />
      ) : (
        <div className="sheet-heading">
          <h2 className="capitalize">{monthLabel(month)}</h2>
          {sheet ? (
            <StatusBadge status={sheet.status} />
          ) : (
            <span className="muted">Ещё нет записей</span>
          )}
        </div>
      )}
      {sheet?.status === 'RETURNED' && (
        <div className="notice notice-danger">
          <strong>Нужны исправления</strong>
          <p>{sheet.return_reason}</p>
        </div>
      )}
      {sheet && !editable && (
        <div className="notice">
          <LockKeyhole size={18} />
          <span>
            {sheet.status === 'PENDING_APPROVAL'
              ? 'Табель у руководителя. Изменения станут доступны, если его вернут на доработку.'
              : 'Табель доступен только для просмотра.'}
          </span>
        </div>
      )}
      {preview.isPending ? (
        <Loading />
      ) : preview.error ? (
        <QueryError error={preview.error} retry={() => void preview.refetch()} />
      ) : (
        <>
          <div className="month-totals">
            <section className="card">
              <p className="muted">Фактически</p>
              <strong>{duration(preview.data.totals.actual_minutes)}</strong>
            </section>
            <section className="card">
              <p className="muted">Приведено, мин</p>
              <strong>{decimal(preview.data.totals.weighted_minutes)}</strong>
            </section>
          </div>
          <section className="card calendar-card">
            <MonthCalendar
              key={month}
              month={month}
              days={preview.data.days}
              onSelect={(date) => setParams({ month: month.slice(0, 7), day: date })}
            />
          </section>
          {preview.data.provisional && (
            <p className="calculation-note">
              Предварительные приведённые значения: расчётные правила ещё не утверждены.
            </p>
          )}
        </>
      )}
      {/* TODO: вернуть блок отправки на согласование. Импортировать Send в импортах выше (Если нужно)
      {editable && (
        <section className="card stack">
          <h2>Готово к согласованию?</h2>
          <p className="muted">
            Проверьте записи за месяц. После отправки редактирование будет приостановлено.
          </p>
          {!sheet.approver_id && (
            <p className="notice">
              Согласующий ещё не назначен. Обратитесь к администратору или руководителю.
            </p>
          )}
          <Button
            disabled={!online || !sheet.approver_id || !preview.data?.totals.actual_minutes}
            onClick={() => setSubmit(sheet)}
          >
            <Send size={18} />
            Отправить на согласование
          </Button>
        </section>
      )}
      */}
      <BottomSheet
        title={day ? dateLabel(day) : 'Записи дня'}
        open={!!day}
        onOpenChange={(open) => {
          if (!open) setParams({ month: month.slice(0, 7) }, { replace: true });
        }}
      >
        {day && <DayWork key={day} date={day} />}
      </BottomSheet>
      {submit && <SubmitSheet sheet={submit} onClose={() => setSubmit(null)} />}
    </div>
  );
}
function SubmitSheet({ sheet, onClose }: { sheet: Sheet; onClose: () => void }) {
  const client = useQueryClient();
  const online = useOnline();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  return (
    <Dialog
      title="Отправить табель?"
      description={`${monthLabel(sheet.month)}. После отправки записи нельзя будет менять до возврата на доработку.`}
      open
      onOpenChange={(open) => {
        if (!open && !busy) onClose();
      }}
      footer={
        <>
          <Button variant="secondary" disabled={busy} onClick={onClose}>
            Отмена
          </Button>
          <Button
            loading={busy}
            disabled={!online}
            onClick={async () => {
              setBusy(true);
              setError(null);
              try {
                await api.POST('/api/v1/timesheets/{id}/submit/', {
                  params: { path: { id: String(sheet.id) } },
                  body: {
                    expected_revision: sheet.revision,
                    reason: 'Табель проверен сотрудником',
                  },
                });
                await refreshWork(client);
                toast.success('Табель отправлен на согласование');
                onClose();
              } catch (cause) {
                setError(cause);
              } finally {
                setBusy(false);
              }
            }}
          >
            Отправить
          </Button>
        </>
      }
    >
      {error !== null && (
        <div className="stack">
          <QueryError error={error} />
          <Button
            variant="secondary"
            onClick={async () => {
              await refreshWork(client);
              onClose();
            }}
          >
            Обновить статус табеля
          </Button>
        </div>
      )}
    </Dialog>
  );
}
