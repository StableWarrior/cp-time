'use client';
import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api, idempotencyKey, type components } from '@cp-time/api-client';
import {
  Badge,
  Button,
  DataTable,
  Drawer,
  Pagination,
  Select,
  type ColumnDef,
} from '@cp-time/ui';
import { Trash2 } from 'lucide-react';
import { FormDialog, reasonField, type FormSpec } from './form-dialog';
import { type LookupKind } from './lookup';
import { isDayOff, useCalendar } from '@cp-time/shared/calendar';
import { useUser } from '../../components/providers';
import { QueryError } from '../../components/api-error';
import type { PaginatedResults, EmployeeOption } from '../../types';

type Entry = components['schemas']['Entry'];

type EntryLabels = {
  employee_name?: string;
  personnel_number?: string;
  department_name?: string;
  position_name?: string;
  work_type_name?: string;
  service_name?: string;
  rate_type_code?: string;
};

const SOURCE_LABELS: Record<Entry['source'], string> = {
  manual: 'Самостоятельно',
  manager: 'За сотрудника',
};

const WEEKEND_RATE_CODE = 'WEEKEND_HOLIDAY';

const formatDateTime = (value: string) =>
  new Intl.DateTimeFormat('ru-RU', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(new Date(value));

const formatMinutes = (minutes: number) => {
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return h > 0 ? `${h}ч ${m}м` : `${m}м`;
};

export default function TimeEntriesPage() {
  const user = useUser();
  const admin = user.roles.includes('ADMIN');
  const manager = user.roles.includes('MANAGER');
  const canWrite = admin || manager;

  const [page, setPage] = useState(1);
  const [employeeId, setEmployeeId] = useState<string>('');
  const [selected, setSelected] = useState<Entry | null>(null);
  const [form, setForm] = useState<FormSpec | null>(null);
  const [deleteConfirm, setDeleteConfirm] = useState<Entry | null>(null);

  const employeeQuery = useQuery({
    queryKey: [user.id, 'employees-list'],
    queryFn: async ({ signal }) => {
      const { data } = await api.GET('/api/v1/employees/', {
        signal,
        params: { query: { page_size: 200, is_active: true } },
      });
      if (!data) return [];
      const paginated = data as PaginatedResults;
      return (paginated.results ?? []).map((r) => {
        const e = r as EmployeeOption;
        return { value: String(e.id), label: `${e.full_name} · № ${e.personnel_number}` };
      });
    },
  });

  const query = useQuery({
    queryKey: [user.id, 'time-entries', page, employeeId],
    queryFn: async ({ signal }) => {
      const params: Record<string, string | number> = {
        page,
        page_size: 20,
        ordering: '-created_at',
      };
      if (employeeId) params.employee_id = Number(employeeId);

      const { data } = await api.GET('/api/v1/time-entries/', {
        signal,
        params: { query: params },
      });
      if (!data) throw new Error('Пустой ответ сервера');
      return data;
    },
  });

  const columns: ColumnDef<Entry>[] = [
    {
      id: 'work_date',
      header: 'Дата',
      cell: ({ row }) => (
        <span>{new Intl.DateTimeFormat('ru-RU').format(new Date(row.original.work_date))}</span>
      ),
    },
    {
      id: 'employee',
      header: 'Сотрудник',
      cell: ({ row }) => (
        <span>
          {(row.original.labels as EntryLabels)?.employee_name || `ID ${row.original.employee_id}`}
          <small>
            {' '}
            № {(row.original.labels as EntryLabels)?.personnel_number || '—'}
          </small>
        </span>
      ),
    },
    {
      id: 'duration_minutes',
      header: 'Минуты',
      cell: ({ row }) => <span>{formatMinutes(row.original.duration_minutes)}</span>,
    },
    {
      id: 'work_type',
      header: 'Тип работ',
      cell: ({ row }) => <span>{(row.original.labels as EntryLabels)?.work_type_name || '—'}</span>,
    },
    {
      id: 'rate_type',
      header: 'Тариф',
      cell: ({ row }) => (
        <Badge tone={(row.original.labels as EntryLabels)?.rate_type_code === 'OVERTIME' ? 'warning' : 'neutral'}>
          {(row.original.labels as EntryLabels)?.rate_type_code || '—'}
        </Badge>
      ),
    },
    {
      id: 'source',
      header: 'Источник',
      cell: ({ row }) => (
        <span className="capitalize">{SOURCE_LABELS[row.original.source]}</span>
      ),
    },
    {
      id: 'created_at',
      header: 'Создана',
      cell: ({ row }) => <span>{formatDateTime(row.original.created_at)}</span>,
    },
  ];

  const resetFilters = () => {
    setEmployeeId('');
    setPage(1);
  };

  const calendar = useCalendar();

  const createForm = (): FormSpec => ({
    title: 'Новая запись времени',
    description: 'Запись будет привязана к отчётному периоду и учтена при расчёте.',
    initial: { work_date: new Date().toISOString().split('T')[0]! },
    fields: [
      {
        name: 'employee_id',
        label: 'Сотрудник',
        type: 'lookup',
        lookup: 'employees' as LookupKind,
        required: true,
      },
      { name: 'work_date', label: 'Дата', type: 'date', required: true },
      {
        name: 'work_type_id',
        label: 'Тип работ',
        type: 'lookup',
        lookup: 'work-types' as LookupKind,
        required: true,
      },
      {
        name: 'rate_type_id',
        label: 'Тариф',
        type: 'lookup',
        lookup: 'rate-types' as LookupKind,
        required: true,
        hideCodes: (v) => (isDayOff(calendar.data, v.work_date || '') ? [] : [WEEKEND_RATE_CODE]),
      },
      {
        name: 'service_id',
        label: 'Сервис',
        type: 'lookup',
        lookup: 'services' as LookupKind,
      },
      {
        name: 'concessionaire_id',
        label: 'Концедент',
        type: 'lookup',
        lookup: 'concessionaires' as LookupKind,
      },
      {
        name: 'hours',
        label: 'Часы',
        type: 'number',
        required: true,
        min: 0,
        max: 24,
      },
      { name: 'comment', label: 'Комментарий', type: 'textarea', maxLength: 2000 },
      reasonField,
    ],
    submit: async (v) => {
      const employeeId = Number(v.employee_id);
      await api.POST('/api/v1/employees/{employee_id}/time-entries/', {
        params: {
          header: { 'Idempotency-Key': idempotencyKey() }, 
          path: { employee_id: employeeId } 
        },
        body: {
          work_date: v.work_date!,
          work_type_id: Number(v.work_type_id),
          rate_type_id: Number(v.rate_type_id),
          service_id: v.service_id ? Number(v.service_id) : null,
          concessionaire_id: v.concessionaire_id ? Number(v.concessionaire_id) : null,
          duration_minutes: Number(v.hours) * 60,
          comment: v.comment || '',
          reason: v.reason || 'Новая операция',
        },
      });
    },
  });

  const editForm = (entry: Entry): FormSpec => ({
    title: `Редактирование записи #${entry.id}`,
    description: `Дата: ${new Intl.DateTimeFormat('ru-RU').format(new Date(entry.work_date))} · ${formatMinutes(entry.duration_minutes)}`,
    initial: {
      work_date: entry.work_date,
      work_type_id: String(entry.work_type_id),
      rate_type_id: String(entry.rate_type_id),
      rate_type_id_code: (entry.labels as EntryLabels)?.rate_type_code || '',
      service_id: entry.service_id ? String(entry.service_id) : '',
      concessionaire_id: entry.concessionaire_id ? String(entry.concessionaire_id) : '',
      hours: String(entry.duration_minutes / 60),
      comment: entry.comment,
    },
    fields: [
      { name: 'work_date', label: 'Дата', type: 'date', required: true },
      {
        name: 'work_type_id',
        label: 'Тип работ',
        type: 'lookup',
        lookup: 'work-types' as LookupKind,
        required: true,
      },
      {
        name: 'rate_type_id',
        label: 'Тариф',
        type: 'lookup',
        lookup: 'rate-types' as LookupKind,
        required: true,
        hideCodes: (v) => (isDayOff(calendar.data, v.work_date || '') ? [] : [WEEKEND_RATE_CODE]),
      },
      {
        name: 'service_id',
        label: 'Сервис',
        type: 'lookup',
        lookup: 'services' as LookupKind,
      },
      {
        name: 'concessionaire_id',
        label: 'Концедент',
        type: 'lookup',
        lookup: 'concessionaires' as LookupKind,
      },
      {
        name: 'hours',
        label: 'Часы',
        type: 'number',
        required: true,
        min: 0,
        max: 24,
      },
      { name: 'comment', label: 'Комментарий', type: 'textarea', maxLength: 2000 },
      reasonField,
    ],
    submit: async (v) => {
      await api.PATCH('/api/v1/time-entries/{id}/', {
        params: {
          header: { 'Idempotency-Key': idempotencyKey() }, 
          path: { id: String(entry.id) } 
        },
        body: {
          expected_revision: entry.revision,
          work_date: v.work_date!,
          work_type_id: Number(v.work_type_id),
          rate_type_id: Number(v.rate_type_id),
          service_id: v.service_id ? Number(v.service_id) : null,
          concessionaire_id: v.concessionaire_id ? Number(v.concessionaire_id) : null,
          duration_minutes: Number(v.hours) * 60,
          comment: v.comment || '',
          reason: v.reason || 'Новая операция',
        },
      });
    },
  });

  const handleDelete = async (entry: Entry) => {
    if (!deleteConfirm) return;
    await api.DELETE('/api/v1/time-entries/{id}/', {
      params: {
        header: { 'Idempotency-Key': idempotencyKey() }, 
        path: { id: String(entry.id) } 
      },
      body: {
        expected_revision: entry.revision,
        reason: 'Удаление записи',
      },
    });
    setDeleteConfirm(null);
    setSelected(null);
  };

  return (
    <div className="stack-lg">
      <div className="page-heading">
        <div>
          <h1>Записи времени</h1>
          <p>Фактические трудозатраты сотрудников по дням.</p>
        </div>
        {canWrite && <Button onClick={() => setForm(createForm())}>Добавить запись</Button>}
      </div>

      <section className="panel">
        <div className="table-toolbar">
          <div className="filter-select">
            <div className="flex items-center gap-2">
              <Select
                label="Поиск по сотруднику"
                value={employeeId}
                onValueChange={(value) => {
                  setEmployeeId(value);
                  setPage(1);
                }}
                options={employeeQuery.data ?? []}
              />
              {employeeId && (
                <Button variant="secondary" onClick={resetFilters}>
                  Сбросить
                </Button>
              )}
            </div>
          </div>
          {query.data && <span className="muted">Найдено: {query.data.count}</span>}
        </div>

        {query.error ? (
          <div className="panel-body">
            <QueryError error={query.error} retry={() => void query.refetch()} />
          </div>
        ) : (
          <>
            <DataTable
              data={query.data?.results ?? []}
              columns={columns}
              rowId={(row) => String(row.id)}
              label="Записи времени"
              loading={query.isPending}
              emptyTitle="Записей пока нет"
              emptyDescription="Записи появятся после внесения трудозатрат."
              onRowClick={(row) => setSelected(row)}
            />
            <Pagination
              page={page}
              pageSize={20}
              count={query.data?.count ?? 0}
              onPageChange={setPage}
              busy={query.isFetching}
            />
          </>
        )}
      </section>

      <Drawer
        title="Запись времени"
        open={!!selected}
        onOpenChange={(open) => {
          if (!open) setSelected(null);
        }}
      >
        {selected && (
          <div className="stack-lg">
            <div className="employee-title">
              <div>
                <h2>Запись #{selected.id}</h2>
                <p className="muted">
                  {new Intl.DateTimeFormat('ru-RU').format(new Date(selected.work_date))} ·{' '}
                  {formatMinutes(selected.duration_minutes)}
                </p>
              </div>
            </div>
            <dl className="details">
              <dt>Сотрудник</dt>
              <dd>{(selected.labels as EntryLabels)?.employee_name || `ID ${selected.employee_id}`}</dd>
              <dt>Дата</dt>
              <dd>{new Intl.DateTimeFormat('ru-RU').format(new Date(selected.work_date))}</dd>
              <dt>Минуты</dt>
              <dd>{selected.duration_minutes} ({formatMinutes(selected.duration_minutes)})</dd>
              <dt>Тип работ</dt>
              <dd>{(selected.labels as EntryLabels)?.work_type_name || '—'}</dd>
              <dt>Тариф</dt>
              <dd>{(selected.labels as EntryLabels)?.rate_type_code || '—'}</dd>
              <dt>Сервис</dt>
              <dd>{(selected.labels as EntryLabels)?.service_name || 'Не распределено'}</dd>
              <dt>Источник</dt>
              <dd>{SOURCE_LABELS[selected.source]}</dd>
              <dt>Создана</dt>
              <dd>{formatDateTime(selected.created_at)}</dd>
              <dt>Обновлена</dt>
              <dd>{formatDateTime(selected.updated_at)}</dd>
              {selected.comment && (
                <>
                  <dt>Комментарий</dt>
                  <dd>{selected.comment}</dd>
                </>
              )}
            </dl>
            {canWrite && (
              <div className="stack">
                <Button variant="secondary" onClick={() => setForm(editForm(selected))}>
                  Редактировать
                </Button>
                <Button
                  variant="danger"
                  onClick={() => setDeleteConfirm(selected)}
                  disabled={query.isFetching}
                >
                  <Trash2 size={16} />
                  Удалить
                </Button>
              </div>
            )}
          </div>
        )}
      </Drawer>

      {form && <FormDialog spec={form} onClose={() => setForm(null)} />}

      {deleteConfirm && (
        <FormDialog
          spec={{
            title: 'Удалить запись?',
            description: `Запись #${deleteConfirm.id} за ${new Intl.DateTimeFormat('ru-RU').format(new Date(deleteConfirm.work_date))} будет удалена без возможности восстановления.`,
            fields: [reasonField],
            submitLabel: 'Удалить',
            submit: async (_v) => {
              await handleDelete(deleteConfirm);
            },
          }}
          onClose={() => setDeleteConfirm(null)}
        />
      )}
    </div>
  );
}

