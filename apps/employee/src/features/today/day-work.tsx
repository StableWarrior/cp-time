import { useRef, useState } from 'react';
import { Link } from 'react-router';
import { useQueryClient } from '@tanstack/react-query';
import { api, ApiError, idempotencyKey } from '@cp-time/api-client';
import { useOnline } from '@cp-time/shared/session';
import { dateLabel, addDays, businessDate } from '@cp-time/shared/dates';
import {
  Button,
  DatePicker,
  Dialog,
  EmptyState,
  Field,
  Progress,
  StatusBadge,
  toast,
} from '@cp-time/ui';
import { Clock3, Copy, Plus, LockKeyhole } from 'lucide-react';
// TODO: раскоментировать если нужно редактирование записи времени
// import { Clock3, Copy, Pencil, Plus, Trash2, LockKeyhole } from 'lucide-react';
import { Loading, Pagination, QueryError } from '../../components/common';
import {
  decimal,
  duration,
  label,
  refreshWork,
  requireData,
  uncertain,
  useDay,
  useEntries,
  useWriteAccess,
  type Entry,
} from '../../lib/data';

export function DayWork({ date }: { date: string }) {
  const online = useOnline();
  const access = useWriteAccess(date);
  const day = useDay(date);
  const [page, setPage] = useState(1);
  const entries = useEntries(date, page);
  const [deleting, setDeleting] = useState<Entry | null>(null);
  const [copying, setCopying] = useState(false);
  const canWrite = online && access.allowed;
  return (
    <div className="stack-lg">
      {access.month.data?.sheet && (
        <div className="day-status">
          <StatusBadge status={access.month.data.sheet.status} />
          <Link to={`/timesheet?month=${date.slice(0, 7)}`}>Табель месяца →</Link>
        </div>
      )}
      {access.month.data?.sheet?.return_reason && access.month.data.sheet.status === 'RETURNED' && (
        <div className="notice notice-danger">
          <strong>Табель возвращён</strong>
          <p>{access.month.data.sheet.return_reason}</p>
        </div>
      )}
      {day.isPending ? (
        <Loading />
      ) : day.error ? (
        <QueryError error={day.error} retry={() => void day.refetch()} />
      ) : (
        <section className="card day-summary" aria-label="Итоги дня">
          <div className="summary-heading">
            <span className="muted">Записано за день</span>
            <Clock3 size={20} />
          </div>
          <div className="day-total">
            {duration(day.data.total_minutes)}
            <span>
              {day.data.norm_minutes === null
                ? 'Норма не задана'
                : `из ${duration(day.data.norm_minutes)} по графику`}
            </span>
          </div>
          {day.data.norm_minutes !== null && day.data.norm_minutes > 0 && (
            <Progress
              value={(day.data.total_minutes / day.data.norm_minutes) * 100}
              label="Заполнение дня по графику"
            />
          )}
          <div className="summary-foot">
            <span>Приведено</span>
            <strong>{decimal(day.data.weighted_minutes)} мин</strong>
          </div>
          {day.data.provisional && (
            <p className="calculation-note">Предварительный расчёт: правила ещё не утверждены.</p>
          )}
          {/* {day.data.warnings.map((warning) => (
            <p
              key={
                {
                  schedule_not_set: 'Для сотрудника не задан рабочий график.',
                  below_norm: 'Записано меньше нормы по графику.',
                  above_norm: 'Записано больше нормы по графику.',
                }[warning] ?? warning
              }
              className="notice notice-warning"
            >
              {{
                schedule_not_set: 'Для сотрудника не задан рабочий график.',
                below_norm: 'Записано меньше нормы по графику.',
                above_norm: 'Записано больше нормы по графику.',
              }[warning] ?? warning}
            </p>
          ))} */}
        </section>
      )}
      {!access.allowed && (
        <div className="notice" role="status">
          <LockKeyhole size={18} />
          <span>{access.reason}</span>
        </div>
      )}
      <section className="stack">
        <div className="section-heading">
          <h2>
            Записи дня{entries.data ? <span className="count">{entries.data.count}</span> : null}
          </h2>
          <Button
            variant="ghost"
            disabled={!canWrite}
            onClick={() => setCopying(true)}
            aria-label="Скопировать записи другого дня"
          >
            <Copy size={18} />
            <span>Копировать</span>
          </Button>
        </div>
        {entries.isPending ? (
          <Loading />
        ) : entries.error ? (
          <QueryError error={entries.error} retry={() => void entries.refetch()} />
        ) : entries.data.count === 0 ? (
          <div className="card">
            <EmptyState
              title="Пока нет записей"
              description={
                canWrite
                  ? 'Добавьте первую запись, чтобы рабочий день появился в табеле.'
                  : 'За этот день рабочее время не внесено.'
              }
              icon={<Clock3 size={26} />}
            />
          </div>
        ) : (
          <>
            <div className="entry-list">
              {entries.data.results.map((entry) => (
                <article className="card entry-card" key={entry.id}>
                  <div className="entry-heading">
                    <div>
                      <h3>{label(entry.labels, 'service_name')}</h3>
                      <p className="muted">{label(entry.labels, 'concessionaire_name')}</p>
                    </div>
                    <strong>{duration(entry.duration_minutes)}</strong>
                  </div>
                  <p className="entry-type">
                    {label(entry.labels, 'work_type_name', 'Вид работ не указан')}
                    <span>·</span>
                    {label(entry.labels, 'rate_type_name', 'Тариф не указан')}
                  </p>
                  {entry.comment && <p className="entry-comment">{entry.comment}</p>}
                  {/* {access.allowed && (
                    <div className="entry-actions">
                      <Button
                        variant="ghost"
                        disabled={!online}
                        onClick={() => setDeleting(entry)}
                        aria-label={`Удалить запись: ${label(entry.labels, 'service_name')}`}
                      >
                        <Trash2 size={17} />
                        Удалить
                      </Button>
                      {online ? (
                        <Button asChild variant="ghost">
                          <Link to={`/entries/${entry.id}/edit`}>
                            <Pencil size={17} />
                            Изменить
                          </Link>
                        </Button>
                      ) : (
                        <Button variant="ghost" disabled>
                          Изменить
                        </Button>
                      )}
                    </div>
                  )} */}
                </article>
              ))}
            </div>
            <Pagination page={page} count={entries.data.count} onChange={setPage} />
          </>
        )}
      </section>
      {canWrite && (
        <Button asChild className="add-time">
          <Link to={`/entries/new?date=${date}`}>
            <Plus size={20} />
            Добавить время
          </Link>
        </Button>
      )}
      {deleting && <DeleteEntry entry={deleting} onClose={() => setDeleting(null)} />}
      {copying && <CopyDay target={date} onClose={() => setCopying(false)} />}
    </div>
  );
}
function DeleteEntry({ entry, onClose }: { entry: Entry; onClose: () => void }) {
  const client = useQueryClient();
  const online = useOnline();
  const key = useRef(idempotencyKey());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  return (
    <Dialog
      title="Удалить запись?"
      description={`${label(entry.labels, 'service_name')} · ${duration(entry.duration_minutes)}. Запись исчезнет из табеля, история изменения сохранится.`}
      open
      onOpenChange={(open) => {
        if (!open && !busy) onClose();
      }}
      footer={
        <>
          <Button variant="secondary" disabled={busy} onClick={onClose}>
            Отмена
          </Button>
          {error instanceof ApiError && error.status === 409 ? (
            <Button
              onClick={async () => {
                await refreshWork(client);
                onClose();
              }}
            >
              Обновить список
            </Button>
          ) : (
            <Button
              variant="danger"
              loading={busy}
              disabled={!online}
              onClick={async () => {
                setBusy(true);
                setError(null);
                try {
                  await api.DELETE('/api/v1/time-entries/{id}/', {
                    params: {
                      path: { id: String(entry.id) },
                      header: { 'Idempotency-Key': key.current },
                    },
                    body: { expected_revision: entry.revision, reason: 'Удаление сотрудником' },
                  });
                  await refreshWork(client);
                  toast.success('Запись удалена');
                  onClose();
                } catch (cause) {
                  setError(cause);
                } finally {
                  setBusy(false);
                }
              }}
            >
              Удалить
            </Button>
          )}
        </>
      }
    >
      {error !== null && <QueryError error={error} />}
    </Dialog>
  );
}
function CopyDay({ target, onClose }: { target: string; onClose: () => void }) {
  const client = useQueryClient();
  const online = useOnline();
  const [source, setSource] = useState(addDays(target, -1));
  const day = useDay(source, source !== target);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [unknown, setUnknown] = useState(false);
  const attempt = useRef<{ key: string; revision: number } | null>(null);
  const blocked = busy || unknown;
  return (
    <Dialog
      title="Скопировать день"
      description={`Записи будут добавлены на ${dateLabel(target)}. Уже внесённое время останется.`}
      open
      onOpenChange={(open) => {
        if (!open && !blocked) onClose();
      }}
      footer={
        <>
          <Button variant="secondary" disabled={blocked} onClick={onClose}>
            Отмена
          </Button>
          <Button
            loading={busy}
            disabled={
              !online ||
              day.isPending ||
              !!day.error ||
              source === target ||
              (!unknown && !day.data?.total_minutes)
            }
            onClick={async () => {
              setBusy(true);
              setError(null);
              if (!attempt.current)
                attempt.current = { key: idempotencyKey(), revision: day.data!.revision };
              try {
                requireData(
                  (
                    await api.POST('/api/v1/time-entries/copy-day/', {
                      params: { header: { 'Idempotency-Key': attempt.current.key } },
                      body: {
                        source_date: source,
                        target_date: target,
                        expected_source_revision: attempt.current.revision,
                        reason: 'Копирование сотрудником',
                      },
                    })
                  ).data,
                );
                await refreshWork(client);
                toast.success('Записи скопированы');
                onClose();
              } catch (cause) {
                setError(cause);
                setUnknown(uncertain(cause));
                if (!uncertain(cause)) attempt.current = null;
              } finally {
                setBusy(false);
              }
            }}
          >
            {unknown ? 'Повторить запрос' : 'Скопировать'}
          </Button>
        </>
      }
    >
      <div className="stack">
        <Field label="Из какого дня" htmlFor="copy-source">
          <DatePicker
            id="copy-source"
            value={source}
            max={businessDate()}
            disabled={blocked}
            onChange={(event) => {
              if (event.target.value) {
                setSource(event.target.value);
                setError(null);
                attempt.current = null;
              }
            }}
          />
        </Field>
        {source === target ? (
          <p role="alert">Выберите другой день.</p>
        ) : day.isPending ? (
          <Loading />
        ) : day.error ? (
          <QueryError error={day.error} retry={() => void day.refetch()} />
        ) : (
          <p className="muted">В выбранном дне: {duration(day.data.total_minutes)}.</p>
        )}
        {error !== null && <QueryError error={error} />}
        {error instanceof ApiError && error.status === 409 && (
          <Button
            variant="secondary"
            onClick={async () => {
              await day.refetch();
              setError(null);
            }}
          >
            Обновить исходный день
          </Button>
        )}
        {unknown && (
          <p role="alert" className="notice notice-warning">
            Ответ не получен. Записи могли сохраниться. Повторите этот запрос: повтор не создаст
            дубликаты.
          </p>
        )}
      </div>
    </Dialog>
  );
}
