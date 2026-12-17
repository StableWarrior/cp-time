'use client';
import { useEffect, useId, useState, type ReactNode } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { ApiError } from '@cp-time/api-client';
import { useOnline } from '@cp-time/shared/session';
import {
  Button,
  Checkbox,
  Dialog,
  ErrorState,
  Field,
  Input,
  Select,
  Textarea,
  toast,
} from '@cp-time/ui';
import { Lookup, type LookupKind } from './lookup';
import { ScopesEditor, type ScopeValue } from './scopes-editor';
export type Values = Record<string, string>;
export type FormField = {
  name: string;
  label: string;
  type?:
    | 'text'
    | 'email'
    | 'password'
    | 'date'
    | 'month'
    | 'number'
    | 'textarea'
    | 'select'
    | 'lookup'
    | 'checkbox'
    | 'scopes';
  required?: boolean;
  hint?: string;
  min?: number;
  max?: number;
  maxLength?: number;
  pattern?: string;
  options?: { value: string; label: string }[];
  lookup?: LookupKind;
  unlinked?: boolean;
  sheetId?: number;
  hideCodes?: (values: Values) => string[];
  show?: (values: Values) => boolean;
};
export type FormSpec = {
  title: string;
  description?: string;
  fields: FormField[];
  initial?: Values;
  submitLabel?: string;
  content?: ReactNode;
  submit: (values: Values) => Promise<unknown>;
};
export const reasonField: FormField = {
  name: 'reason',
  label: 'Примечание',
  type: 'textarea',
  required: false,
  maxLength: 500,
  hint: 'Коротко опишите причину. Она сохранится в журнале действий.',
};
function flatten(value: unknown, prefix = ''): Record<string, string> {
  if (Array.isArray(value)) return { [prefix]: value.map(String).join(' ') };
  if (value && typeof value === 'object')
    return Object.fromEntries(
      Object.entries(value).flatMap(([key, v]) =>
        Object.entries(flatten(v, prefix ? `${prefix}.${key}` : key)),
      ),
    );
  return { [prefix]: String(value) };
}
export function FormDialog({
  spec,
  onClose,
  onSuccess,
}: {
  spec: FormSpec;
  onClose: () => void;
  onSuccess?: () => void;
}) {
  const id = useId();
  const client = useQueryClient();
  const online = useOnline();
  const [values, setValues] = useState<Values>(spec.initial || {});
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<Error | null>(null);
  const [dirty, setDirty] = useState(false);
  const [discard, setDiscard] = useState(false);
  const [opener] = useState(() => document.activeElement);
  const uncertain =
    error instanceof TypeError ||
    (error instanceof ApiError && [403, 404, 409, 500, 502, 503, 504].includes(error.status));
  const fields = spec.fields.filter((f) => !f.show || f.show(values));
  const change = (key: string, value: string) => {
    setValues((v) => ({ ...v, [key]: value }));
    setDirty(true);
    setErrors((e) => ({ ...e, [key]: '' }));
  };
  const close = () => {
    if (!busy) {
      if (dirty) setDiscard(true);
      else onClose();
    }
  };
  useEffect(() => {
    const leave = (event: BeforeUnloadEvent) => {
      if (dirty) {
        event.preventDefault();
        event.returnValue = '';
      }
    };
    window.addEventListener('beforeunload', leave);
    return () => window.removeEventListener('beforeunload', leave);
  }, [dirty]);
  useEffect(() => {
    for (const f of spec.fields) {
      if (!f.hideCodes) continue;
      const code = values[`${f.name}_code`];
      if (code && f.hideCodes(values).includes(code)) {
        setValues((v) => ({ ...v, [f.name]: '', [`${f.name}_label`]: '', [`${f.name}_code`]: '' }));
      }
    }
  }, [values, spec.fields]);
  const refresh = async () => {
    await client.invalidateQueries();
    onSuccess?.();
    onClose();
  };
  return (
    <>
      <Dialog
        open
        title={spec.title}
        {...(spec.description ? { description: spec.description } : {})}
        onOpenChange={(open) => {
          if (!open) close();
        }}
        onCloseAutoFocus={(e) => {
          e.preventDefault();
          if (opener instanceof HTMLElement && opener.isConnected) opener.focus();
          else document.querySelector<HTMLElement>('h1')?.focus();
        }}
        footer={
          <>
            <Button variant="secondary" disabled={busy} onClick={close}>
              Отмена
            </Button>
            <Button type="submit" form={id} loading={busy} disabled={!online || uncertain}>
              {spec.submitLabel || 'Сохранить'}
            </Button>
          </>
        }
      >
        <form
          id={id}
          className="stack"
          noValidate
          onSubmit={async (event) => {
            event.preventDefault();
            if (busy || !online || uncertain) return;
            const invalid: Record<string, string> = {};
            for (const f of fields) {
              const v = values[f.name] || '';
              if (f.required && (!v.trim() || (f.type === 'checkbox' && v !== 'true')))
                invalid[f.name] =
                  f.type === 'checkbox' ? 'Подтвердите решение.' : 'Заполните поле.';
              else if (
                f.type === 'scopes' &&
                (JSON.parse(v || '[]') as ScopeValue[]).some((row) => !row.department_id)
              )
                invalid[f.name] = 'Выберите подразделение в каждой строке.';
              else if (v && f.type === 'email' && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v))
                invalid[f.name] = 'Укажите корректный email.';
              else if (
                v &&
                f.type === 'number' &&
                (!Number.isFinite(Number(v)) ||
                  (f.min !== undefined && Number(v) < f.min) ||
                  (f.max !== undefined && Number(v) > f.max))
              )
                invalid[f.name] = 'Проверьте числовое значение.';
              else if (v && f.pattern && !new RegExp(f.pattern).test(v))
                invalid[f.name] = 'Проверьте формат значения.';
            }
            setErrors(invalid);
            if (Object.keys(invalid).length) {
              document.getElementById(`${id}-${Object.keys(invalid)[0]}`)?.focus();
              return;
            }
            setBusy(true);
            setError(null);
            try {
              await spec.submit(values);
              toast.success('Изменения сохранены');
              await refresh();
            } catch (cause) {
              const failure =
                cause instanceof Error ? cause : new Error('Не удалось сохранить изменения.');
              setError(failure);
              if (failure instanceof ApiError) setErrors(flatten(failure.fields || {}));
            } finally {
              setBusy(false);
            }
          }}
        >
          {spec.content}
          <div className="management-form-grid">
            {fields.map((f) => {
              const fieldId = `${id}-${f.name}`;
              const value = values[f.name] || '';
              const message = errors[f.name];
              return (
                <div
                  key={f.name}
                  className={
                    f.type === 'textarea' || f.type === 'checkbox' || f.type === 'scopes'
                      ? 'management-form-wide'
                      : undefined
                  }
                >
                  <Field
                    htmlFor={fieldId}
                    label={f.label}
                    {...(f.required ? { required: true } : {})}
                    {...(message ? { error: message } : f.hint ? { hint: f.hint } : {})}
                  >
                    {f.type === 'scopes' ? (
                      <ScopesEditor
                        value={value}
                        disabled={busy}
                        onChange={(v) => change(f.name, v)}
                      />
                    ) : f.type === 'lookup' ? (
                      <Lookup
                        id={fieldId}
                        title={f.label}
                        kind={f.lookup!}
                        value={value}
                        {...(values[`${f.name}_label`] ? { label: values[`${f.name}_label`] } : {})}
                        disabled={busy}
                        {...(f.unlinked ? { unlinked: true } : {})}
                        {...(f.sheetId ? { sheetId: f.sheetId } : {})}
                        {...(f.hideCodes ? { hideCodes: f.hideCodes(values) } : {})}
                        onChange={(option) => {
                          change(f.name, option ? String(option.id) : '');
                          change(`${f.name}_label`, option?.name || '');
                          change(`${f.name}_code`, option?.code || '');
                        }}
                      />
                    ) : f.type === 'select' ? (
                      <Select
                        id={fieldId}
                        label={f.label}
                        value={value}
                        options={f.options || []}
                        disabled={busy}
                        onValueChange={(v) => change(f.name, v)}
                      />
                    ) : f.type === 'checkbox' ? (
                      <Checkbox
                        id={fieldId}
                        aria-invalid={!!message}
                        checked={value === 'true'}
                        disabled={busy}
                        onCheckedChange={(v) => change(f.name, v === true ? 'true' : 'false')}
                      />
                    ) : f.type === 'textarea' ? (
                      <Textarea
                        id={fieldId}
                        value={value}
                        rows={3}
                        maxLength={f.maxLength}
                        disabled={busy}
                        onChange={(e) => change(f.name, e.target.value)}
                        aria-invalid={!!message}
                        aria-describedby={
                          message ? `${fieldId}-error` : f.hint ? `${fieldId}-hint` : undefined
                        }
                      />
                    ) : (
                      <Input
                        id={fieldId}
                        type={f.type || 'text'}
                        value={value}
                        autoComplete={f.type === 'password' ? 'new-password' : 'off'}
                        min={f.min}
                        max={f.max}
                        maxLength={f.maxLength}
                        disabled={busy}
                        onChange={(e) => change(f.name, e.target.value)}
                        aria-invalid={!!message}
                        aria-describedby={
                          message ? `${fieldId}-error` : f.hint ? `${fieldId}-hint` : undefined
                        }
                      />
                    )}
                  </Field>
                </div>
              );
            })}
          </div>
          {error && (
            <div className="stack">
              <ErrorState
                title="Изменение не подтверждено"
                description={
                  error instanceof TypeError
                    ? 'Ответ сервера не получен. Обновите список и проверьте результат перед повтором.'
                    : error.message
                }
                {...(error instanceof ApiError && error.correlationId
                  ? { correlationId: error.correlationId }
                  : {})}
              />
              {Object.entries(errors)
                .filter(([key]) => !fields.some((f) => f.name === key))
                .map(([key, message]) => (
                  <p key={key} role="alert">
                    {message}
                  </p>
                ))}
              <Button variant="secondary" onClick={() => void refresh()}>
                Закрыть и обновить список
              </Button>
            </div>
          )}
          {!online && (
            <p role="status">Нет подключения. Сохранение доступно после восстановления связи.</p>
          )}
        </form>
      </Dialog>
      <Dialog
        open={discard}
        title="Отменить несохранённые изменения?"
        description="Введённые значения будут удалены из формы."
        onOpenChange={setDiscard}
        footer={
          <>
            <Button variant="secondary" onClick={() => setDiscard(false)}>
              Продолжить ввод
            </Button>
            <Button variant="danger" onClick={onClose}>
              Отменить изменения
            </Button>
          </>
        }
      >
        {null}
      </Dialog>
    </>
  );
}
