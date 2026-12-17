import { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api } from '@cp-time/api-client';
import { BottomSheet, Button, Input, Spinner } from '@cp-time/ui';
import { Check, ChevronsUpDown, Search } from 'lucide-react';
import { Pagination, QueryError } from '../../components/common';
import { employeeKey, requireData } from '../../lib/data';

const paths = {
  services: '/api/v1/directories/services/',
  concessionaires: '/api/v1/directories/concessionaires/',
  'work-types': '/api/v1/directories/work-types/',
  'rate-types': '/api/v1/directories/rate-types/',
} as const;
const details = {
  services: '/api/v1/directories/services/{id}/',
  concessionaires: '/api/v1/directories/concessionaires/{id}/',
  'work-types': '/api/v1/directories/work-types/{id}/',
  'rate-types': '/api/v1/directories/rate-types/{id}/',
} as const;
export function DirectoryPicker({
  kind,
  value,
  onChange,
  title,
  optional = false,
  disabled = false,
  error,
  hideCodes,
}: {
  kind: keyof typeof paths;
  value: number | null;
  onChange: (value: number | null) => void;
  title: string;
  optional?: boolean;
  disabled?: boolean;
  error?: string;
  hideCodes?: string[];
}) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState('');
  const [debounced, setDebounced] = useState('');
  const [page, setPage] = useState(1);
  useEffect(() => {
    const timer = setTimeout(() => {
      setDebounced(search);
      setPage(1);
    }, 250);
    return () => clearTimeout(timer);
  }, [search]);
  const selected = useQuery({
    queryKey: [...employeeKey, 'directory', kind, value],
    enabled: value !== null,
    queryFn: async ({ signal }) =>
      requireData(
        (await api.GET(details[kind], { params: { path: { id: String(value!) } }, signal })).data,
      ),
  });
  const selectedCode = selected.data?.code;
  useEffect(() => {
    if (value !== null && selectedCode && hideCodes?.includes(selectedCode)) onChange(null);
  }, [value, selectedCode, hideCodes, onChange]);
  const query = useQuery({
    queryKey: [...employeeKey, 'directory', kind, debounced, page],
    enabled: open,
    queryFn: async ({ signal }) =>
      requireData(
        (
          await api.GET(paths[kind], {
            params: { query: { is_active: true, search: debounced, page, page_size: 20 } },
            signal,
          })
        ).data,
      ),
  });
  const choose = (id: number | null) => {
    onChange(id);
    setOpen(false);
  };
  return (
    <div className="ui-field">
      <span className="field-label">
        {title}
        {!optional && ' *'}
      </span>
      <Button
        variant="secondary"
        className="directory-trigger"
        disabled={disabled}
        onClick={() => setOpen(true)}
        aria-haspopup="dialog"
        aria-label={title}
        aria-invalid={!!error}
        aria-describedby={error ? `${kind}-error` : undefined}
      >
        <span>
          {value === null
            ? optional
              ? 'Без распределения'
              : 'Выберите значение'
            : (selected.data?.name ?? (selected.isPending ? 'Загрузка…' : `Запись №${value}`))}
        </span>
        <ChevronsUpDown size={18} />
      </Button>
      {error && (
        <p role="alert" id={`${kind}-error`} className="ui-field-error">
          {error}
        </p>
      )}
      {selected.error && (
        <QueryError error={selected.error} retry={() => void selected.refetch()} />
      )}
      <BottomSheet
        title={title}
        open={open}
        onOpenChange={setOpen}
        description="Найдите и выберите значение из справочника."
      >
        <div className="stack">
          <div className="directory-search">
            <Search size={18} />
            <Input
              autoFocus
              aria-label={`Поиск: ${title}`}
              placeholder="Поиск по названию…"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
          </div>
          {optional && (
            <Button variant="ghost" onClick={() => choose(null)}>
              Без распределения{value === null && <Check size={18} />}
            </Button>
          )}
          {query.isPending ? (
            <Spinner />
          ) : query.error ? (
            <QueryError error={query.error} retry={() => void query.refetch()} />
          ) : (
            <>
              <div className="directory-results">
                {query.data.results.length === 0 && (
                  <p className="muted">Ничего не найдено. Уточните поиск.</p>
                )}
                {query.data.results.filter((item) => !hideCodes?.includes(item.code)).map((item) => (
                  <Button key={item.id} variant="ghost" onClick={() => choose(item.id)}>
                    <span>
                      {item.name}
                      <small>{item.code}</small>
                    </span>
                    {value === item.id && <Check size={18} />}
                  </Button>
                ))}
              </div>
              <Pagination page={page} count={query.data.count} onChange={setPage} />
            </>
          )}
        </div>
      </BottomSheet>
    </div>
  );
}
