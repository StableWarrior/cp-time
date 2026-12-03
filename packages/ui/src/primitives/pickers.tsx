'use client';
import { useId, useState, type ComponentProps } from 'react';
import * as PopoverPrimitive from '@radix-ui/react-popover';
import { Command } from 'cmdk';
import { Check, ChevronsUpDown } from 'lucide-react';
import { DayPicker } from 'react-day-picker';
import { ru } from 'react-day-picker/locale';
import { Input, Field, type SelectOption } from './fields';
import { Button } from './button';

export function Combobox({
  value,
  onValueChange,
  options,
  label,
  disabled = false,
  id,
}: {
  value: string;
  onValueChange: (value: string) => void;
  options: SelectOption[];
  label: string;
  disabled?: boolean;
  id?: string;
}) {
  const [open, setOpen] = useState(false);
  const listId = useId();
  return (
    <PopoverPrimitive.Root open={open} onOpenChange={setOpen}>
      <PopoverPrimitive.Trigger asChild>
        <Button
          id={id}
          variant="secondary"
          role="combobox"
          aria-expanded={open}
          aria-controls={listId}
          aria-label={label}
          disabled={disabled}
          className="ui-combobox"
        >
          {options.find((option) => option.value === value)?.label || 'Выберите значение'}
          <ChevronsUpDown size={16} />
        </Button>
      </PopoverPrimitive.Trigger>
      <PopoverPrimitive.Portal>
        <PopoverPrimitive.Content className="ui-popover ui-combobox-content" sideOffset={6}>
          <Command>
            <Command.Input placeholder="Поиск…" aria-label={`Поиск: ${label}`} />
            <Command.List id={listId}>
              <Command.Empty>Ничего не найдено</Command.Empty>
              {options.map((option) => (
                <Command.Item
                  key={option.value}
                  value={`${option.value} ${option.label}`}
                  disabled={!!option.disabled}
                  onSelect={() => {
                    onValueChange(option.value);
                    setOpen(false);
                  }}
                >
                  {option.label}
                  {option.value === value && <Check size={16} aria-hidden="true" />}
                </Command.Item>
              ))}
            </Command.List>
          </Command>
        </PopoverPrimitive.Content>
      </PopoverPrimitive.Portal>
    </PopoverPrimitive.Root>
  );
}
export const SearchableSelect = Combobox;
export function Calendar(props: ComponentProps<typeof DayPicker>) {
  return <DayPicker locale={ru} weekStartsOn={1} showOutsideDays {...props} />;
}
export function DatePicker(props: Omit<ComponentProps<'input'>, 'type'>) {
  return <Input type="date" {...props} />;
}
export function MonthPicker(props: Omit<ComponentProps<'input'>, 'type'>) {
  return <Input type="month" {...props} />;
}
export const ReportingPeriodPicker = MonthPicker;
export function DateRangePicker({
  from,
  to,
  onChange,
  label = 'Диапазон дат',
}: {
  from: string;
  to: string;
  onChange: (range: { from: string; to: string }) => void;
  label?: string;
}) {
  const id = useId();
  return (
    <fieldset className="ui-date-range">
      <legend>{label}</legend>
      <Field htmlFor={`${id}-from`} label="С">
        <DatePicker
          id={`${id}-from`}
          value={from}
          max={to || undefined}
          onChange={(e) => onChange({ from: e.target.value, to })}
        />
      </Field>
      <Field htmlFor={`${id}-to`} label="По">
        <DatePicker
          id={`${id}-to`}
          value={to}
          min={from || undefined}
          onChange={(e) => onChange({ from, to: e.target.value })}
        />
      </Field>
    </fieldset>
  );
}
export function DurationInput({
  value,
  onChange,
  disabled = false,
}: {
  value: number;
  onChange: (minutes: number) => void;
  disabled?: boolean;
}) {
  const id = useId();
  return (
    <fieldset className="ui-duration">
      <legend>Продолжительность</legend>
      <div className="ui-duration-fields">
        <Field htmlFor={`${id}-hours`} label="Часы">
          <Input
            id={`${id}-hours`}
            inputMode="numeric"
            type="number"
            min={0}
            max={24}
            value={Math.floor(value / 60)}
            disabled={disabled}
            onChange={(e) =>
              onChange(
                Math.min(1440, Math.max(0, Math.trunc(Number(e.target.value))) * 60 + (value % 60)),
              )
            }
          />
        </Field>
        <Field htmlFor={`${id}-minutes`} label="Минуты">
          <Input
            id={`${id}-minutes`}
            inputMode="numeric"
            type="number"
            min={0}
            max={59}
            value={value % 60}
            disabled={disabled}
            onChange={(e) =>
              onChange(
                Math.min(
                  1440,
                  Math.floor(value / 60) * 60 +
                    Math.min(59, Math.max(0, Math.trunc(Number(e.target.value)))),
                ),
              )
            }
          />
        </Field>
      </div>
      <div className="ui-presets">
        {[15, 30, 60, 120, 240, 480].map((minutes) => (
          <Button
            key={minutes}
            size="small"
            variant="secondary"
            disabled={disabled}
            aria-pressed={value === minutes}
            onClick={() => onChange(minutes)}
          >
            {minutes < 60 ? `${minutes} мин` : `${minutes / 60} ч`}
          </Button>
        ))}
      </div>
    </fieldset>
  );
}
