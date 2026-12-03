'use client';
import { useEffect, useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { useQueryClient } from '@tanstack/react-query';
import { api, ApiError } from '@cp-time/api-client';
import { useOnline } from '@cp-time/shared/session';
import { monthLabel } from '@cp-time/shared/dates';
import { Button, Dialog, Field, Textarea, ErrorState, toast } from '@cp-time/ui';
import { refreshApprovals, type Sheet } from './queries';

export type Decision = { mode: 'approve' | 'return' | 'bulk'; items: Sheet[] };
export function DecisionDialog({
  decision,
  onClose,
  onSuccess,
}: {
  decision: Decision;
  onClose: () => void;
  onSuccess: () => void;
}) {
  const client = useQueryClient();
  const online = useOnline();
  const returning = decision.mode === 'return';
  const [opener] = useState(() => document.activeElement);
  const [error, setError] = useState<Error | null>(null);
  const [discard, setDiscard] = useState<'close' | 'refresh' | null>(null);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting, isDirty },
    setError: fieldError,
  } = useForm<{ reason: string }>({
    resolver: zodResolver(
      z.object({
        reason: z
          .string()
          .trim()
          .max(500, 'Не больше 500 символов')
          .min(returning ? 1 : 0, 'Укажите причину возврата'),
      }),
    ),
    defaultValues: { reason: '' },
  });
  const failedRevision = error instanceof ApiError && [403, 404, 409].includes(error.status);
  const close = () => {
    if (!isSubmitting) {
      if (isDirty) setDiscard('close');
      else onClose();
    }
  };
  useEffect(() => {
    const leave = (event: BeforeUnloadEvent) => {
      if (isDirty) {
        event.preventDefault();
        event.returnValue = '';
      }
    };
    window.addEventListener('beforeunload', leave);
    return () => window.removeEventListener('beforeunload', leave);
  }, [isDirty]);
  const finishRefresh = async () => {
    await refreshApprovals(client);
    onSuccess();
    onClose();
  };
  const title = returning
    ? 'Вернуть табель на доработку?'
    : decision.mode === 'bulk'
      ? `Согласовать табели: ${decision.items.length}?`
      : 'Согласовать табель?';
  return (
    <>
      <Dialog
        open
        onOpenAutoFocus={(event) => {
          if (returning) {
            event.preventDefault();
            document.getElementById('decision-reason')?.focus();
          }
        }}
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          if (opener instanceof HTMLElement && opener.isConnected) opener.focus();
          else document.querySelector<HTMLElement>('.approval-drawer')?.focus();
        }}
        title={title}
        description={
          returning
            ? 'Сотрудник получит причину возврата и сможет исправить записи.'
            : 'После согласования записи будут доступны только для просмотра.'
        }
        onOpenChange={(open) => {
          if (!open) close();
        }}
        footer={
          <>
            <Button variant="secondary" disabled={isSubmitting} onClick={close}>
              Отмена
            </Button>
            <Button
              form="approval-decision"
              type="submit"
              loading={isSubmitting}
              disabled={!online || failedRevision}
            >
              {returning
                ? 'Вернуть на доработку'
                : decision.mode === 'bulk'
                  ? 'Согласовать выбранные'
                  : 'Согласовать'}
            </Button>
          </>
        }
      >
        <form
          id="approval-decision"
          className="stack"
          noValidate
          onSubmit={handleSubmit(async (values) => {
            setError(null);
            const reason = values.reason || 'Табель проверен согласующим';
            try {
              if (decision.mode === 'bulk')
                await api.POST('/api/v1/timesheets/bulk-approve/', {
                  body: {
                    items: decision.items.map((item) => ({
                      id: item.id,
                      expected_revision: item.revision,
                    })),
                    reason,
                  },
                });
              else {
                const item = decision.items[0]!;
                await api.POST(
                  returning
                    ? '/api/v1/timesheets/{id}/return/'
                    : '/api/v1/timesheets/{id}/approve/',
                  {
                    params: { path: { id: String(item.id) } },
                    body: { expected_revision: item.revision, reason },
                  },
                );
              }
              await refreshApprovals(client);
              toast.success(
                returning
                  ? 'Табель возвращён на доработку'
                  : decision.mode === 'bulk'
                    ? 'Выбранные табели согласованы'
                    : 'Табель согласован',
              );
              onSuccess();
              onClose();
            } catch (cause) {
              const failure =
                cause instanceof Error ? cause : new Error('Не удалось выполнить действие.');
              setError(failure);
              if (
                failure instanceof ApiError &&
                failure.fields &&
                typeof failure.fields === 'object'
              ) {
                const message = Reflect.get(failure.fields, 'reason');
                if (message)
                  fieldError('reason', {
                    message: Array.isArray(message) ? message.join(' ') : String(message),
                  });
              }
            }
          })}
        >
          <ul className="decision-sheets">
            {decision.items.map((item) => (
              <li key={item.id}>
                <strong>{item.employee_name}</strong>
                <span>
                  № {item.personnel_number} · {monthLabel(item.month)}
                </span>
              </li>
            ))}
          </ul>
          {decision.mode === 'bulk' && (
            <p className="approval-note">
              Все выбранные табели будут согласованы одним действием. Если хотя бы один изменился
              или недоступен, ни один не будет согласован.
            </p>
          )}
          <Field
            htmlFor="decision-reason"
            label={returning ? 'Причина возврата' : 'Комментарий к решению'}
            required={returning}
            {...(errors.reason?.message
              ? { error: errors.reason.message }
              : {
                  hint: returning
                    ? 'Опишите, что сотруднику нужно исправить. До 500 символов.'
                    : 'Необязательно · до 500 символов',
                })}
          >
            <Textarea
              id="decision-reason"
              autoFocus={returning}
              rows={4}
              disabled={isSubmitting}
              aria-invalid={!!errors.reason}
              aria-describedby={errors.reason ? 'decision-reason-error' : 'decision-reason-hint'}
              {...register('reason')}
            />
          </Field>
          {error && (
            <div className="stack">
              <ErrorState
                title="Решение не подтверждено"
                description={
                  error instanceof ApiError && error.status === 409
                    ? 'Табель изменился. Проверьте актуальные сведения перед новым решением. Введённый комментарий остался в форме.'
                    : error instanceof TypeError
                      ? 'Ответ сервера не получен. Обновите список и проверьте статус перед повторным решением.'
                      : error.message
                }
                {...(error instanceof ApiError && error.correlationId
                  ? { correlationId: error.correlationId }
                  : {})}
              />
              <Button
                variant="secondary"
                onClick={() => {
                  if (isDirty) setDiscard('refresh');
                  else void finishRefresh();
                }}
              >
                Закрыть и обновить список
              </Button>
            </div>
          )}
          {!online && (
            <p className="approval-note" role="status">
              Нет подключения. Решение можно отправить после восстановления связи.
            </p>
          )}
        </form>
      </Dialog>
      <Dialog
        open={discard !== null}
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          document.getElementById('decision-reason')?.focus();
        }}
        title="Отменить ввод комментария?"
        description="Комментарий не отправлен и будет удалён из формы."
        onOpenChange={(open) => {
          if (!open) setDiscard(null);
        }}
        footer={
          <>
            <Button variant="secondary" onClick={() => setDiscard(null)}>
              Продолжить ввод
            </Button>
            <Button
              variant="danger"
              onClick={() => {
                if (discard === 'refresh') void finishRefresh();
                else onClose();
              }}
            >
              Отменить ввод
            </Button>
          </>
        }
      >
        {null}
      </Dialog>
    </>
  );
}
