'use client';
import { useState } from 'react';
import { Plus, MoreHorizontal, Info, FolderOpen, Search, ArrowRight } from 'lucide-react';
import {
  Avatar,
  Badge,
  BottomSheet,
  Breadcrumbs,
  Button,
  Calendar,
  ChartContainer,
  Checkbox,
  Combobox,
  CommandPalette,
  ConfirmDialog,
  ContextMenu,
  DataTable,
  DatePicker,
  DateRangePicker,
  Dialog,
  Drawer,
  DurationInput,
  EmptyState,
  ErrorState,
  Field,
  HoursDisplay,
  IconButton,
  Input,
  MonthPicker,
  Pagination,
  PercentageDisplay,
  Popover,
  Progress,
  RadioGroup,
  RadioItem,
  SegmentedControl,
  Select,
  Skeleton,
  Spinner,
  StatusBadge,
  Switch,
  Tabs,
  Textarea,
  ThemeControl,
  Tooltip,
  DropdownMenu,
  toast,
  type ColumnDef,
} from '@cp-time/ui';
import { Brand } from '../../components/brand';
const options = [
  { value: 'engineering', label: 'Разработка и сопровождение информационных систем' },
  { value: 'support', label: 'Техническая поддержка' },
  { value: 'analytics', label: 'Аналитика и проектирование' },
];
const sampleRows = Array.from({ length: 45 }, (_, index) => ({
  id: index + 1,
  name: index === 0 ? 'Демонстрационный сотрудник с очень длинным именем' : 'Сотрудник UI Kit',
  department: options[index % options.length]!.label,
  minutes: 390 + index,
  status: (['DRAFT', 'PENDING_APPROVAL', 'RETURNED', 'APPROVED', 'CLOSED'] as const)[index % 5]!,
}));
const columns: ColumnDef<(typeof sampleRows)[number]>[] = [
  {
    accessorKey: 'name',
    header: 'Сотрудник',
    cell: ({ row }) => (
      <span className="employee-title">
        <Avatar name={row.original.name} />
        <span>{row.original.name}</span>
      </span>
    ),
  },
  { accessorKey: 'department', header: 'Подразделение' },
  {
    id: 'hours',
    header: 'Фактическое время',
    meta: { numeric: true },
    cell: ({ row }) => <HoursDisplay minutes={row.original.minutes} />,
  },
  {
    id: 'status',
    header: 'Статус',
    cell: ({ row }) => <StatusBadge status={row.original.status} />,
  },
];
export function UIKit() {
  const [selected, setSelected] = useState('');
  const [duration, setDuration] = useState(390);
  const [range, setRange] = useState({ from: '2026-11-01', to: '2026-11-28' });
  const [day, setDay] = useState<Date | undefined>(new Date(2026, 10, 12));
  const [tab, setTab] = useState('all');
  const [segment, setSegment] = useState('list');
  const [page, setPage] = useState(1);
  const [command, setCommand] = useState(false);
  const items = [
    { label: 'Показать уведомление', onSelect: () => toast.success('Действие выполнено') },
    { label: 'Недоступное действие', onSelect: () => {}, disabled: true },
  ];
  return (
    <main className="kit-page">
      <header className="kit-header">
        <div>
          <Brand />
          <h1 style={{ marginTop: 24 }}>UI Kit</h1>
          <p className="muted">Внутренний каталог · демонстрационные данные · только development</p>
        </div>
        <ThemeControl />
      </header>
      <div className="kit-grid">
        <section className="kit-section kit-wide">
          <h2>Токены и типографика</h2>
          <div className="kit-colors">
            {['background', 'surface', 'primary', 'success', 'warning', 'danger', 'info'].map(
              (color) => (
                <div className="kit-color" key={color}>
                  <span style={{ background: `var(--${color})` }} />
                  {color}
                </div>
              ),
            )}
          </div>
          <p style={{ marginTop: 20 }}>
            Inter · Основной текст 14 px · Таблицы 13 px · Подписи 12 px
          </p>
        </section>
        <section className="kit-section">
          <h2>Кнопки и действия</h2>
          <div className="stack">
            <div className="row">
              <Button onClick={() => toast.success('Сохранено')}>
                <Plus size={16} />
                Добавить
              </Button>
              <Button variant="secondary" onClick={() => toast('Вторичное действие')}>
                Вторичная
              </Button>
              <Button variant="ghost" onClick={() => toast('Действие')}>
                Текстовая
                <ArrowRight size={16} />
              </Button>
              <Button variant="danger" onClick={() => toast.error('Пример сообщения')}>
                Удалить
              </Button>
            </div>
            <div className="row">
              <Button size="small">Маленькая</Button>
              <Button size="large">Большая</Button>
              <Button disabled>Недоступно</Button>
              <Button loading>Сохранение</Button>
              <Tooltip content="Справка о компоненте">
                <IconButton label="Справка">
                  <Info size={18} />
                </IconButton>
              </Tooltip>
            </div>
          </div>
        </section>
        <section className="kit-section">
          <h2>Статусы и обратная связь</h2>
          <div className="stack">
            <div className="row">
              {(['DRAFT', 'PENDING_APPROVAL', 'RETURNED', 'APPROVED', 'CLOSED'] as const).map(
                (status) => (
                  <StatusBadge key={status} status={status} />
                ),
              )}
            </div>
            <div className="row">
              <Badge tone="info">Информация</Badge>
              <Avatar name="Мария Петрова" />
              <Spinner />
              <HoursDisplay minutes={390} />
              <PercentageDisplay value="12.50" />
            </div>
            <Progress value={68} label="Заполнение 68 процентов" />
            <Skeleton />
          </div>
        </section>
        <section className="kit-section">
          <h2>Форма</h2>
          <div className="stack">
            <Field htmlFor="kit-name" label="Название" hint="Краткое понятное название">
              <Input
                id="kit-name"
                placeholder="Введите название"
                aria-describedby="kit-name-hint"
              />
            </Field>
            <Field htmlFor="kit-error" label="Обязательное поле" error="Укажите значение">
              <Input id="kit-error" aria-invalid="true" aria-describedby="kit-error-error" />
            </Field>
            <Field htmlFor="kit-disabled" label="Недоступное поле">
              <Input id="kit-disabled" disabled value="Период закрыт" />
            </Field>
            <Field htmlFor="kit-comment" label="Комментарий">
              <Textarea id="kit-comment" placeholder="Уточните детали работы" />
            </Field>
          </div>
        </section>
        <section className="kit-section">
          <h2>Выбор значений</h2>
          <div className="stack">
            <Field htmlFor="kit-select" label="Подразделение">
              <Select id="kit-select" label="Подразделение" options={options} />
            </Field>
            <Field htmlFor="kit-combo" label="Поиск подразделения">
              <Combobox
                id="kit-combo"
                label="Поиск подразделения"
                options={options}
                value={selected}
                onValueChange={setSelected}
              />
            </Field>
            <label className="ui-choice">
              <Checkbox aria-label="Выбрать все" />
              Выбрать все
            </label>
            <label className="ui-choice">
              <Switch aria-label="Уведомления" defaultChecked />
              Уведомления
            </label>
            <RadioGroup defaultValue="mine" aria-label="Область">
              <RadioItem label="Только мои" value="mine" />
              <RadioItem label="Вся команда" value="team" />
            </RadioGroup>
          </div>
        </section>
        <section className="kit-section">
          <h2>Дата и продолжительность</h2>
          <div className="stack">
            <Field htmlFor="kit-date" label="Дата">
              <DatePicker id="kit-date" defaultValue="2026-11-28" />
            </Field>
            <Field htmlFor="kit-month" label="Месяц">
              <MonthPicker id="kit-month" defaultValue="2026-11" />
            </Field>
            <DateRangePicker {...range} onChange={setRange} />
            <DurationInput value={duration} onChange={setDuration} />
          </div>
        </section>
        <section className="kit-section">
          <h2>Календарь и навигация</h2>
          <div className="stack">
            <Calendar
              mode="single"
              selected={day}
              onSelect={setDay}
              defaultMonth={new Date(2026, 10, 1)}
            />
            <Breadcrumbs items={[{ label: 'Обзор', href: '/management' }, { label: 'UI Kit' }]} />
            <SegmentedControl
              label="Представление"
              value={segment}
              onValueChange={setSegment}
              options={[
                { value: 'list', label: 'Список' },
                { value: 'matrix', label: 'Матрица' },
              ]}
            />
            <Tabs
              value={tab}
              onValueChange={setTab}
              tabs={[
                { value: 'all', label: 'Все', content: 'Все записи' },
                { value: 'pending', label: 'На согласовании', content: 'Ожидающие записи' },
              ]}
            />
          </div>
        </section>
        <section className="kit-section kit-wide" id="overlays">
          <h2>Диалоги, панели и меню</h2>
          <div className="row">
            <Dialog
              title="Пример диалога"
              description="Проверьте переход Tab, Escape и возврат фокуса."
              trigger={<Button variant="secondary">Открыть диалог</Button>}
            >
              <Field htmlFor="dialog-field" label="Комментарий">
                <Textarea id="dialog-field" />
              </Field>
            </Dialog>
            <ConfirmDialog
              title="Подтвердить действие?"
              description="Это демонстрация подтверждения в UI Kit."
              trigger={<Button variant="secondary">Подтверждение</Button>}
              onConfirm={() => {
                toast.success('Подтверждено');
              }}
            />
            <Drawer
              title="Детали записи"
              description="Контекстная панель"
              trigger={<Button variant="secondary">Открыть drawer</Button>}
            >
              <div className="stack">
                <Field htmlFor="drawer-name" label="Название">
                  <Input id="drawer-name" defaultValue="Пример длинного названия работы" />
                </Field>
                <DurationInput value={duration} onChange={setDuration} />
                <p>Панель сохраняет контекст страницы и возвращает фокус после закрытия.</p>
              </div>
            </Drawer>
            <BottomSheet
              title="Добавить время"
              description="Мобильная панель"
              trigger={<Button variant="secondary">Bottom sheet</Button>}
            >
              <DurationInput value={duration} onChange={setDuration} />
            </BottomSheet>
            <Popover label="Сведения" trigger={<Button variant="secondary">Popover</Button>}>
              <p>Дополнительная информация</p>
            </Popover>
            <DropdownMenu
              label="Действия"
              trigger={
                <IconButton label="Меню действий">
                  <MoreHorizontal size={18} />
                </IconButton>
              }
              items={items}
            />
            <Button variant="secondary" onClick={() => setCommand(true)}>
              <Search size={16} />
              Командная палитра
            </Button>
            <ContextMenu label="Контекстное меню" items={items}>
              <span tabIndex={0}>Контекстное меню: правый клик / Shift F10</span>
            </ContextMenu>
          </div>
          <CommandPalette open={command} onOpenChange={setCommand} items={items} />
        </section>
        <section className="kit-section kit-wide">
          <h2>Таблица · длинные названия · 45 записей</h2>
          <DataTable
            data={sampleRows.slice((page - 1) * 10, page * 10)}
            columns={columns}
            rowId={(row) => String(row.id)}
            label="Демонстрационная таблица"
          />
          <Pagination page={page} pageSize={10} count={sampleRows.length} onPageChange={setPage} />
        </section>
        <section className="kit-section">
          <h2>Пустое состояние</h2>
          <EmptyState
            icon={<FolderOpen size={28} />}
            title="Записей пока нет"
            description="Добавьте первую запись рабочего времени."
            action={<Button onClick={() => toast('Пример действия')}>Добавить запись</Button>}
          />
        </section>
        <section className="kit-section">
          <h2>Ошибка и загрузка</h2>
          <div className="stack">
            <ErrorState
              description="Пример ошибки соединения."
              correlationId="ui-kit-example"
              onRetry={() => toast('Повтор запроса')}
            />
            <DataTable
              data={[]}
              columns={columns}
              rowId={(row) => String(row.id)}
              label="Загрузка"
              loading
            />
          </div>
        </section>
        <section className="kit-section kit-wide">
          <ChartContainer
            title="Контейнер аналитики"
            description="Единицы измерения и источник описываются рядом с графиком."
          >
            <EmptyState
              title="Нет данных за период"
              description="График появится, когда будут доступны результаты расчёта."
            />
          </ChartContainer>
        </section>
      </div>
    </main>
  );
}
