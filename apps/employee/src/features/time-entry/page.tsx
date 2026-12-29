import { useCallback, useRef, useState } from 'react';
import { useBeforeUnload, useBlocker, useNavigate, useParams, useSearchParams } from 'react-router';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Controller, useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { api, ApiError, idempotencyKey } from '@cp-time/api-client';
import { useOnline, useUser } from '@cp-time/shared/session';
import { isDayOff, useCalendar } from '@cp-time/shared/calendar';
import { businessDate, isISODate } from '@cp-time/shared/dates';
import { Button, DatePicker, Dialog, DurationInput, Field, Textarea, toast } from '@cp-time/ui';
import { Save } from 'lucide-react';
import { Back, Loading, PageHeading, QueryError } from '../../components/common';
import {
  employeeKey,
  refreshWork,
  requireData,
  uncertain,
  useWriteAccess,
  type Entry,
} from '../../lib/data';
import { DirectoryPicker } from './directory-picker';

const NO_CODES: string[] = [];
const WEEKDAY_HIDDEN = ['WEEKEND_HOLIDAY'];

const schema = z.object({
  work_date: z.iso.date('Укажите дату'),
  service_id: z.number().int().positive().nullable(),
  concessionaire_id: z.number().int().positive().nullable(),
  work_type_id: z.number().int().min(1, 'Выберите вид работ'),
  rate_type_id: z.number().int().min(1, 'Выберите тариф'),
  duration_minutes: z
    .number()
    .int()
    .min(1, 'Укажите продолжительность больше нуля')
    .max(1440, 'Не больше 24 часов за день'),
  comment: z.string().max(2000, 'Не больше 2000 символов'),
});
type Values = z.infer<typeof schema>;
const fieldNames = Object.keys(schema.shape) as (keyof Values)[];
function valuesOf(entry: Entry): Values {
  return {
    work_date: entry.work_date,
    service_id: entry.service_id,
    concessionaire_id: entry.concessionaire_id,
    work_type_id: entry.work_type_id,
    rate_type_id: entry.rate_type_id,
    duration_minutes: entry.duration_minutes,
    comment: entry.comment,
  };
}
export function Component() {
  const { id } = useParams();
  const user = useUser();
  const [search] = useSearchParams();
  const entry = useQuery({
    queryKey: [...employeeKey, user.employee_id, 'entry', id],
    enabled: !!id,
    queryFn: async ({ signal }) =>
      requireData(
        (
          await api.GET('/api/v1/time-entries/{id}/', {
            params: { path: { id: String(id) } },
            signal,
          })
        ).data,
      ),
  });
  if (id && entry.isPending) return <Loading />;
  if (id && entry.error)
    return (
      <div className="stack">
        <Back />
        <QueryError error={entry.error} retry={() => void entry.refetch()} />
      </div>
    );
  if (entry.data && (entry.data.employee_id !== user.employee_id || entry.data.is_deleted))
    return (
      <div className="card stack">
        <Back />
        <h1>Запись недоступна</h1>
        <p>В личном приложении можно изменять только свои действующие записи.</p>
      </div>
    );
  const requestedDate = search.get('date');
  const date = isISODate(requestedDate) ? requestedDate : businessDate();
  return <Editor key={id || 'new'} initial={entry.data ?? null} date={date} />;
}
function Editor({ initial, date }: { initial: Entry | null; date: string }) {
  const client = useQueryClient();
  const online = useOnline();
  const navigate = useNavigate();
  const [base, setBase] = useState(initial);
  const [error, setError] = useState<unknown>(null);
  const [unknown, setUnknown] = useState(false);
  const [reload, setReload] = useState(false);
  const [reloading, setReloading] = useState(false);
  const allowLeave = useRef(false);
  const attempt = useRef<string | null>(null);
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: initial
      ? valuesOf(initial)
      : {
          work_date: date,
          service_id: null,
          concessionaire_id: null,
          work_type_id: 0,
          rate_type_id: 0,
          duration_minutes: 60,
          comment: '',
        },
  });
  const { errors, isDirty, isSubmitting } = form.formState;
  const currentDate = form.watch('work_date');
  const access = useWriteAccess(currentDate);
  const original = useWriteAccess(base?.work_date || currentDate);
  const policy = useQuery({
    queryKey: [...employeeKey, 'policy'],
    queryFn: async ({ signal }) =>
      requireData((await api.GET('/api/v1/time-entry-settings/', { signal })).data),
  });
  const calendar = useCalendar();
  const blocker = useBlocker(() => !allowLeave.current && (isDirty || unknown));
  useBeforeUnload(
    useCallback(
      (event) => {
        if (!allowLeave.current && (isDirty || unknown)) {
          event.preventDefault();
          event.returnValue = '';
        }
      },
      [isDirty, unknown],
    ),
  );
  const frozen = isSubmitting || unknown || (!!base && !original.allowed);
  const submit = form.handleSubmit(async (values) => {
    if (!policy.data || !access.allowed || !original.allowed || !online) return;
    const moving = !!base && values.work_date !== base.work_date;
    if (
      values.service_id === null &&
      !policy.data.allow_unallocated_service &&
      (!base || moving || base.service_id !== null)
    ) {
      form.setError('service_id', { message: 'Выберите сервис' });
      return;
    }
    if (
      values.concessionaire_id === null &&
      !policy.data.allow_unallocated_concessionaire &&
      (!base || moving || base.concessionaire_id !== null)
    ) {
      form.setError('concessionaire_id', { message: 'Выберите концедента' });
      return;
    }
    setError(null);
    attempt.current ??= idempotencyKey();
    try {
      if (base)
        await api.PATCH('/api/v1/time-entries/{id}/', {
          params: { path: { id: String(base.id) }, header: { 'Idempotency-Key': attempt.current } },
          body: {
            ...Object.fromEntries(
              Object.entries(values).filter(([key, value]) => value !== Reflect.get(base, key)),
            ),
            expected_revision: base.revision,
            reason: 'Изменение сотрудником',
          },
        });
      else
        await api.POST('/api/v1/time-entries/', {
          params: { header: { 'Idempotency-Key': attempt.current } },
          body: { ...values, reason: 'Ввод сотрудником' },
        });
      await refreshWork(client);
      allowLeave.current = true;
      toast.success(base ? 'Запись обновлена' : 'Время сохранено');
      navigate(`/timesheet?month=${values.work_date.slice(0, 7)}&day=${values.work_date}`, {
        replace: true,
      });
    } catch (cause) {
      setError(cause);
      setUnknown(uncertain(cause));
      if (!uncertain(cause)) attempt.current = null;
      if (cause instanceof ApiError && cause.fields && typeof cause.fields === 'object') {
        for (const field of fieldNames) {
          const message = Reflect.get(cause.fields, field);
          if (message)
            form.setError(field, {
              message: Array.isArray(message) ? message.join(' ') : String(message),
            });
        }
      }
    }
  });
  return (
    <div className="stack-lg">
      <div>
        <Back />
        <PageHeading
          title={base ? 'Изменить запись' : 'Добавить время'}
          subtitle="Фактическое время за рабочий день"
        />
      </div>
      <form className="entry-form stack-lg" noValidate onSubmit={submit}>
        <fieldset disabled={frozen} className="form-fields card stack-lg">
          <Field
            label="Дата"
            htmlFor="entry-date"
            required
            {...(errors.work_date?.message ? { error: errors.work_date.message } : {})}
          >
            <DatePicker
              id="entry-date"
              max={businessDate()}
              min={access.employee.data?.start_date}
              aria-invalid={!!errors.work_date}
              {...form.register('work_date')}
            />
          </Field>
          <Controller
            name="service_id"
            control={form.control}
            render={({ field }) => (
              <DirectoryPicker
                kind="services"
                title="Сервис / проект"
                value={field.value}
                onChange={field.onChange}
                optional={policy.data?.allow_unallocated_service ?? false}
                disabled={frozen}
                {...(errors.service_id?.message ? { error: errors.service_id.message } : {})}
              />
            )}
          />
          <Controller
            name="concessionaire_id"
            control={form.control}
            render={({ field }) => (
              <DirectoryPicker
                kind="concessionaires"
                title="Концедент"
                value={field.value}
                onChange={field.onChange}
                optional={policy.data?.allow_unallocated_concessionaire ?? false}
                disabled={frozen}
                {...(errors.concessionaire_id?.message
                  ? { error: errors.concessionaire_id.message }
                  : {})}
              />
            )}
          />
          <Controller
            name="work_type_id"
            control={form.control}
            render={({ field }) => (
              <DirectoryPicker
                kind="work-types"
                title="Вид работ"
                value={field.value || null}
                onChange={(value) => field.onChange(value ?? 0)}
                disabled={frozen}
                {...(errors.work_type_id?.message ? { error: errors.work_type_id.message } : {})}
              />
            )}
          />
          <Controller
            name="rate_type_id"
            control={form.control}
            render={({ field }) => (
              <DirectoryPicker
                kind="rate-types"
                title="Тариф"
                value={field.value || null}
                onChange={(value) => field.onChange(value ?? 0)}
                disabled={frozen}
                hideCodes={isDayOff(calendar.data, currentDate) ? NO_CODES : WEEKDAY_HIDDEN}
                {...(errors.rate_type_id?.message ? { error: errors.rate_type_id.message } : {})}
              />
            )}
          />
          <div>
            <Controller
              name="duration_minutes"
              control={form.control}
              render={({ field }) => (
                <DurationInput value={field.value} onChange={field.onChange} disabled={frozen} />
              )}
            />
            {errors.duration_minutes?.message && (
              <p role="alert" className="ui-field-error">
                {errors.duration_minutes.message}
              </p>
            )}
          </div>
          <Field
            label="Комментарий"
            htmlFor="entry-comment"
            hint="Необязательно · до 2000 символов"
            {...(errors.comment?.message ? { error: errors.comment.message } : {})}
          >
            <Textarea
              id="entry-comment"
              rows={3}
              placeholder="Коротко опишите выполненную работу"
              aria-invalid={!!errors.comment}
              aria-describedby={errors.comment ? 'entry-comment-error' : 'entry-comment-hint'}
              {...form.register('comment')}
            />
          </Field>
        </fieldset>
        {!access.allowed && <p className="notice">{access.reason}</p>}
        {!original.allowed && base?.work_date !== currentDate && (
          <p className="notice">Исходный день: {original.reason}</p>
        )}
        {policy.error && <QueryError error={policy.error} retry={() => void policy.refetch()} />}
        {error !== null && <QueryError error={error} />}
        {unknown && (
          <p role="alert" className="notice notice-warning">
            Ответ не получен. Запись могла сохраниться. Повторите запрос, не закрывая форму: повтор
            не создаст дубликат.
          </p>
        )}
        {error instanceof ApiError && error.status === 409 && (
          <Button variant="secondary" onClick={() => setReload(true)}>
            Загрузить актуальные данные
          </Button>
        )}
        <footer className="form-footer">
          <Button
            type="submit"
            loading={isSubmitting}
            disabled={!online || !policy.data || !access.allowed || !original.allowed}
          >
            <Save size={18} />
            {unknown ? 'Повторить запрос' : 'Сохранить время'}
          </Button>
        </footer>
      </form>
      <Dialog
        title="Выйти без сохранения?"
        description={
          unknown
            ? 'Ответ сервера неизвестен. Сначала повторите запрос в этой форме, чтобы проверить сохранение.'
            : 'Введённые изменения будут потеряны.'
        }
        open={blocker.state === 'blocked'}
        onOpenChange={(open) => {
          if (!open && blocker.state === 'blocked') blocker.reset();
        }}
        footer={
          <>
            <Button
              variant="secondary"
              onClick={() => {
                if (blocker.state === 'blocked') blocker.reset();
              }}
            >
              Остаться
            </Button>
            {!unknown && (
              <Button
                variant="danger"
                onClick={() => {
                  if (blocker.state === 'blocked') blocker.proceed();
                }}
              >
                Выйти без сохранения
              </Button>
            )}
          </>
        }
      >
        {null}
      </Dialog>
      <Dialog
        title="Обновить данные записи?"
        description="Введённые изменения будут заменены актуальной версией сервера."
        open={reload}
        onOpenChange={(value) => {
          if (!reloading) setReload(value);
        }}
        footer={
          <>
            <Button variant="secondary" disabled={reloading} onClick={() => setReload(false)}>
              Отмена
            </Button>
            <Button
              loading={reloading}
              onClick={async () => {
                setReloading(true);
                try {
                  await refreshWork(client);
                  if (base) {
                    const latest = requireData(
                      (
                        await api.GET('/api/v1/time-entries/{id}/', {
                          params: { path: { id: String(base.id) } },
                        })
                      ).data,
                    );
                    if (latest.is_deleted) throw new ApiError('Запись уже удалена.', 404);
                    setBase(latest);
                    form.reset(valuesOf(latest));
                  }
                  setError(null);
                  setReload(false);
                } catch (cause) {
                  setError(cause);
                  setReload(false);
                } finally {
                  setReloading(false);
                }
              }}
            >
              Заменить данные
            </Button>
          </>
        }
      >
        {null}
      </Dialog>
    </div>
  );
}
