'use client';
import { useId, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api } from '@cp-time/api-client';
import { Button, Dialog, Input, Pagination, Spinner } from '@cp-time/ui';
import { ChevronsUpDown } from 'lucide-react';
import { useUser } from '../../components/providers';
import { QueryError } from '../../components/api-error';
import { useDebounce } from '../../lib/queries';
export type LookupKind =
  | 'users'
  | 'employees'
  | 'departments'
  | 'positions'
  | 'schedules'
  | 'people'
  | 'rules'
  | 'approvers'
  | 'catalogs-departments'
  | 'work-types'
  | 'rate-types'
  | 'services'
  | 'concessionaires';
import type { PaginatedResults, CatalogOption, EmployeeOption } from '../../types';

export type Option = { id: number; name: string; code?: string };

export function Lookup({
  kind,
  title,
  value,
  label,
  onChange,
  disabled,
  unlinked,
  sheetId,
  id,
  hideCodes,
}: {
  kind: LookupKind;
  title: string;
  value: string;
  label?: string;
  onChange: (option: Option | null) => void;
  disabled?: boolean;
  unlinked?: boolean;
  sheetId?: number;
  id?: string;
  hideCodes?: string[];
}) {
  const user = useUser();
  const generated = useId();
  const trigger = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const debounced = useDebounce(search);
  const selectedUser = useQuery({
    queryKey: [user.id, 'management-selected-user', value],
    enabled: kind === 'users' && Boolean(value) && !label,
    queryFn: async ({ signal }) => {
      const { data } = await api.GET('/api/v1/users/{id}/', {
        signal,
        params: { path: { id: value } },
      });
      if (!data) throw new Error('Пустой ответ сервера');
      return data.username;
    },
  });
  const query = useQuery({
    queryKey: [user.id, 'management-lookup', kind, sheetId, unlinked, debounced, page],
    enabled: open,
    queryFn: async ({ signal }) => {
      const params = { query: { search: debounced, page, page_size: 20, is_active: true } };
      if (kind === 'users') {
        const { data } = await api.GET('/api/v1/users/', {
          signal,
          params: { query: { ...params.query, ...(unlinked ? { unlinked: true } : {}) } },
        });
        if (!data) throw new Error('Пустой ответ сервера');
        return { ...data, results: data.results.map((r) => ({ id: r.id, name: r.username })) };
      }
      if (kind === 'approvers') {
        const { data } = await api.GET('/api/v1/timesheets/{id}/approvers/', {
          signal,
          params: {
            path: { id: String(sheetId) },
            query: { search: debounced, page, page_size: 20 },
          },
        });
        if (!data) throw new Error('Пустой ответ сервера');
        return {
          ...data,
          results: data.results.filter((r) => r.id !== user.id),
        };
      }
      if (kind === 'people') {
        const { data } = await api.GET('/api/v1/people/', { signal, params });
        if (!data) throw new Error('Пустой ответ сервера');
        return {
          ...data,
          results: data.results.map((r) => ({
            id: r.id,
            name: [r.last_name, r.first_name, r.middle_name].filter(Boolean).join(' '),
          })),
        };
      }
      if (kind === 'rules') {
        const { data } = await api.GET('/api/v1/calculation-rules/', {
          signal,
          params: { query: { page, page_size: 20 } },
        });
        if (!data) throw new Error('Пустой ответ сервера');
        return {
          ...data,
          results: data.results
            .filter((r) => r.status !== 'RETIRED')
            .map((r) => ({
              id: r.id,
              name: `${r.version} · ${r.status === 'APPROVED' ? 'Утверждена' : 'Предварительная'}`,
            })),
        };
      }
      if (kind === 'catalogs-departments') {
        const { data } = await api.GET('/api/v1/departments/', { signal, params });
        if (!data) throw new Error('Пустой ответ сервера');
        return {
          ...data,
          results: data.results.map((r) => ({ id: r.id, name: `${r.name} · ${r.code}` })),
        };
      }
      const paths = {
        departments: '/api/v1/departments/',
        positions: '/api/v1/positions/',
        schedules: '/api/v1/work-schedules/',
        employees: '/api/v1/employees/',
        'work-types': '/api/v1/directories/work-types/',
        'rate-types': '/api/v1/directories/rate-types/',
        services: '/api/v1/directories/services/',
        concessionaires: '/api/v1/directories/concessionaires/',
      } as const;
      const knownPaths = new Set(Object.keys(paths));
      if (!knownPaths.has(kind)) {
        throw new Error(`Unknown lookup kind: ${kind}`);
      }
      const path = paths[kind as keyof typeof paths];
      const { data } = await api.GET(path, { signal, params });
      if (!data) throw new Error('Пустой ответ сервера');
      const paginated = data as PaginatedResults;
      if (kind === 'employees') {
        return {
          ...paginated,
          results: (paginated.results ?? []).map((r) => {
            const e = r as EmployeeOption;
            return { id: e.id, name: `${e.full_name} · № ${e.personnel_number}` };
          }),
        };
      }
      return {
        ...paginated,
        results: (paginated.results ?? []).map((r) => {
          const c = r as CatalogOption;
          return { id: c.id, name: `${c.name} · ${c.code}`, code: c.code };
        }),
      };
    },
  });
  return (
    <>
      <Button
        id={id}
        ref={trigger}
        variant="secondary"
        className="management-lookup"
        aria-label={title}
        aria-haspopup="dialog"
        disabled={disabled}
        onClick={() => setOpen(true)}
      >
        <span>
          {value ? label || selectedUser.data || 'Значение выбрано' : 'Выберите значение'}
        </span>
        <ChevronsUpDown size={16} />
      </Button>
      <Dialog
        open={open}
        onOpenChange={setOpen}
        title={`Выбор: ${title}`}
        description={
          kind === 'approvers'
            ? 'Показаны активные согласующие с доступом ко всему месяцу. Самосогласование исключено.'
            : 'Выберите запись из списка.'
        }
        onOpenAutoFocus={(e) => {
          e.preventDefault();
          document.getElementById(generated)?.focus();
        }}
        onCloseAutoFocus={(e) => {
          e.preventDefault();
          trigger.current?.focus();
        }}
      >
        <div className="stack">
          {kind !== 'rules' && (
            <Input
              id={generated}
              aria-label={`Поиск: ${title}`}
              placeholder="Поиск"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
            />
          )}
          <Button
            variant="ghost"
            onClick={() => {
              onChange(null);
              setOpen(false);
            }}
          >
            Снять выбор
          </Button>
          {query.isPending ? (
            <Spinner />
          ) : query.error ? (
            <QueryError error={query.error} retry={() => void query.refetch()} />
          ) : (
            <>
              <div className="management-options">
                {query.data.results
                  .filter((option: Option) => !option.code || !hideCodes?.includes(option.code))
                  .map((option: Option) => (
                  <Button
                    key={option.id}
                    variant="ghost"
                    onClick={() => {
                      onChange(option);
                      setOpen(false);
                    }}
                  >
                    {option.name}
                  </Button>
                ))}
                {query.data.results.filter((option: Option) => !option.code || !hideCodes?.includes(option.code)).length === 0 && (
                  <p className="muted">Подходящих записей нет.</p>
                )}
              </div>
              <Pagination
                page={page}
                pageSize={20}
                count={query.data.count}
                onPageChange={setPage}
                busy={query.isFetching}
              />
            </>
          )}
        </div>
      </Dialog>
    </>
  );
}
