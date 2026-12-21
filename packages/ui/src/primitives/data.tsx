'use client';
import type { ReactNode } from 'react';
import * as TabsPrimitive from '@radix-ui/react-tabs';
import {
  flexRender,
  getCoreRowModel,
  useReactTable,
  type ColumnDef,
  type RowData,
} from '@tanstack/react-table';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import { Button } from './button';
import { EmptyState, Skeleton } from './feedback';

export type { ColumnDef } from '@tanstack/react-table';
declare module '@tanstack/react-table' {
  // Generic parameters must match the upstream interface for declaration merging.
  // eslint-disable-next-line @typescript-eslint/no-unused-vars
  interface ColumnMeta<TData extends RowData, TValue> {
    numeric?: boolean;
    rightAlign?: boolean;
  }
}
export function DataTable<T>({
  data,
  columns,
  label,
  loading = false,
  emptyTitle = 'Записей пока нет',
  emptyDescription,
  rowId,
  onRowClick,
}: {
  data: T[];
  columns: ColumnDef<T>[];
  label: string;
  loading?: boolean;
  emptyTitle?: string;
  emptyDescription?: string;
  rowId: (row: T) => string;
  onRowClick?: (row: T) => void;
}) {
  const table = useReactTable({
    data,
    columns,
    getCoreRowModel: getCoreRowModel(),
    getRowId: rowId,
    manualPagination: true,
  });
  if (loading)
    return (
      <div aria-label="Загрузка таблицы" role="status" className="ui-table-loading">
        {[1, 2, 3, 4, 5].map((row) => (
          <Skeleton key={row} />
        ))}
      </div>
    );
  if (!data.length)
    return (
      <EmptyState
        title={emptyTitle}
        {...(emptyDescription ? { description: emptyDescription } : {})}
      />
    );
  return (
    <div className="ui-table-scroll" role="region" aria-label={label} tabIndex={0}>
      <table className="ui-table">
        <caption className="ui-sr-only">{label}</caption>
        <thead>
          {table.getHeaderGroups().map((group) => (
            <tr key={group.id}>
              {group.headers.map((header) => (
                <th
                  scope="col"
                  key={header.id}
                  className={`${header.column.columnDef.meta?.numeric ? 'ui-numeric-cell' : ''} ${header.column.columnDef.meta?.rightAlign ? 'ui-right-cell' : ''}`.trim() || undefined}
                >
                  {header.isPlaceholder
                    ? null
                    : flexRender(header.column.columnDef.header, header.getContext())}
                </th>
              ))}
            </tr>
          ))}
        </thead>
        <tbody>
          {table.getRowModel().rows.map((row) => (
            <tr key={row.id} onClick={() => onRowClick?.(row.original)} className="ui-table-row">
              {row.getVisibleCells().map((cell) => (
                <td
                  key={cell.id}
                  className={`${cell.column.columnDef.meta?.numeric ? 'ui-numeric-cell' : ''} ${cell.column.columnDef.meta?.rightAlign ? 'ui-right-cell' : ''}`.trim() || undefined}
                >
                  {flexRender(cell.column.columnDef.cell, cell.getContext())}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
export function Pagination({
  page,
  pageSize,
  count,
  onPageChange,
  busy = false,
}: {
  page: number;
  pageSize: number;
  count: number;
  onPageChange: (page: number) => void;
  busy?: boolean;
}) {
  const total = Math.max(1, Math.ceil(count / pageSize));
  return (
    <nav aria-label="Страницы таблицы" className="ui-pagination">
      <span aria-live="polite">
        {count
          ? `${(page - 1) * pageSize + 1}–${Math.min(count, page * pageSize)} из ${count}`
          : '0 записей'}
      </span>
      <div>
        <Button
          variant="secondary"
          size="small"
          disabled={busy || page <= 1}
          onClick={() => onPageChange(page - 1)}
          aria-label="Предыдущая страница"
        >
          <ChevronLeft size={16} />
        </Button>
        <span>
          Страница {page} из {total}
        </span>
        <Button
          variant="secondary"
          size="small"
          disabled={busy || page >= total}
          onClick={() => onPageChange(page + 1)}
          aria-label="Следующая страница"
        >
          <ChevronRight size={16} />
        </Button>
      </div>
    </nav>
  );
}
export function Tabs({
  tabs,
  value,
  onValueChange,
}: {
  tabs: { value: string; label: string; content: ReactNode }[];
  value: string;
  onValueChange: (value: string) => void;
}) {
  return (
    <TabsPrimitive.Root className="ui-tabs-root" value={value} onValueChange={onValueChange}>
      <TabsPrimitive.List className="ui-tabs" aria-label="Разделы">
        {tabs.map((tab) => (
          <TabsPrimitive.Trigger className="ui-tab" key={tab.value} value={tab.value}>
            {tab.label}
          </TabsPrimitive.Trigger>
        ))}
      </TabsPrimitive.List>
      {tabs.map((tab) => (
        <TabsPrimitive.Content className="ui-tab-content" key={tab.value} value={tab.value}>
          {tab.content}
        </TabsPrimitive.Content>
      ))}
    </TabsPrimitive.Root>
  );
}
export function SegmentedControl({
  options,
  value,
  onValueChange,
  label,
}: {
  options: { value: string; label: string }[];
  value: string;
  onValueChange: (value: string) => void;
  label: string;
}) {
  return (
    <div role="group" aria-label={label} className="ui-segmented">
      {options.map((option) => (
        <Button
          key={option.value}
          variant="ghost"
          aria-pressed={value === option.value}
          onClick={() => onValueChange(option.value)}
        >
          {option.label}
        </Button>
      ))}
    </div>
  );
}
export function Breadcrumbs({ items }: { items: { label: string; href?: string }[] }) {
  return (
    <nav aria-label="Путь страницы">
      <ol className="ui-breadcrumbs">
        {items.map((item, index) => (
          <li key={index}>
            {item.href ? (
              <a href={item.href}>{item.label}</a>
            ) : (
              <span aria-current="page">{item.label}</span>
            )}
            {index < items.length - 1 && <ChevronRight size={12} aria-hidden="true" />}
          </li>
        ))}
      </ol>
    </nav>
  );
}
export function ChartContainer({
  title,
  description,
  children,
}: {
  title: string;
  description: string;
  children: ReactNode;
}) {
  return (
    <figure className="ui-chart">
      <figcaption>
        <h3>{title}</h3>
        <p>{description}</p>
      </figcaption>
      {children}
    </figure>
  );
}
export function HoursDisplay({ minutes }: { minutes: number }) {
  if (!Number.isSafeInteger(minutes) || minutes < 0) return <span>—</span>;
  return (
    <span className="ui-number">
      {Math.floor(minutes / 60)} ч{minutes % 60 ? ` ${minutes % 60} мин` : ''}
    </span>
  );
}
export function PercentageDisplay({ value }: { value: string }) {
  return <span className="ui-number">{value.replace('.', ',')} %</span>;
}
