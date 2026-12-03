'use client';
import { Button, Checkbox } from '@cp-time/ui';
import { Lookup } from './lookup';
export type ScopeValue = {
  department_id: number;
  department_name: string;
  include_descendants: boolean;
};
export function ScopesEditor({
  value,
  onChange,
  disabled,
}: {
  value: string;
  onChange: (value: string) => void;
  disabled: boolean;
}) {
  const rows: ScopeValue[] = value ? JSON.parse(value) : [];
  const save = (next: ScopeValue[]) => onChange(JSON.stringify(next));
  return (
    <div className="stack">
      <p className="muted">
        Руководитель видит только назначенные подразделения. Пустой список убирает область доступа.
      </p>
      {rows.map((row, index) => (
        <div className="management-scope" key={index}>
          <Lookup
            title={`Подразделение ${index + 1}`}
            kind="departments"
            value={row.department_id ? String(row.department_id) : ''}
            label={row.department_name}
            disabled={disabled}
            onChange={(option) =>
              save(
                rows.map((r, i) =>
                  i === index
                    ? { ...r, department_id: option?.id || 0, department_name: option?.name || '' }
                    : r,
                ),
              )
            }
          />
          <label className="ui-choice">
            <Checkbox
              disabled={disabled}
              checked={row.include_descendants}
              onCheckedChange={(v) =>
                save(
                  rows.map((r, i) => (i === index ? { ...r, include_descendants: v === true } : r)),
                )
              }
            />
            Включая дочерние
          </label>
          <Button
            variant="ghost"
            disabled={disabled}
            aria-label={`Убрать подразделение ${index + 1}`}
            onClick={() => save(rows.filter((_, i) => i !== index))}
          >
            Убрать
          </Button>
        </div>
      ))}
      <Button
        variant="secondary"
        disabled={disabled || rows.length >= 100}
        onClick={() =>
          save([...rows, { department_id: 0, department_name: '', include_descendants: false }])
        }
      >
        Добавить подразделение
      </Button>
    </div>
  );
}
