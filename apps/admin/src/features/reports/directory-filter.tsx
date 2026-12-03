'use client';
import { useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api } from '@cp-time/api-client';
import { Button, Dialog, Input, Pagination, Spinner } from '@cp-time/ui';
import { Check, ChevronsUpDown } from 'lucide-react';
import { useUser } from '../../components/providers';
import { QueryError } from '../../components/api-error';
import { useDebounce } from '../../lib/queries';
const paths = {
  departments: '/api/v1/departments/',
  services: '/api/v1/directories/services/',
  concessionaires: '/api/v1/directories/concessionaires/',
  work_types: '/api/v1/directories/work-types/',
  rate_types: '/api/v1/directories/rate-types/',
} as const;
export type FilterOption = { id: number; name: string };
export function DirectoryFilter({
  kind,
  title,
  value,
  onChange,
  unallocated = false,
}: {
  kind: keyof typeof paths;
  title: string;
  value: FilterOption | null;
  onChange: (value: FilterOption | null) => void;
  unallocated?: boolean;
}) {
  const user = useUser();
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState('');
  const debounced = useDebounce(search);
  const [page, setPage] = useState(1);
  const trigger = useRef<HTMLButtonElement>(null);
  const query = useQuery({
    queryKey: [user.id, 'report-directory', kind, debounced, page],
    enabled: open,
    queryFn: async ({ signal }) => {
      const { data } = await api.GET(paths[kind], {
        signal,
        params: { query: { search: debounced, page, page_size: 20 } },
      });
      if (!data) throw new Error('Пустой ответ сервера');
      return data;
    },
  });
  const choose = (option: FilterOption | null) => {
    onChange(option);
    setOpen(false);
  };
  return (
    <div className="report-filter">
      <span className="report-filter-label">{title}</span>
      <Button
        ref={trigger}
        variant="secondary"
        aria-label={title}
        aria-haspopup="dialog"
        className="report-filter-trigger"
        onClick={() => setOpen(true)}
      >
        <span>{value?.name || 'Все'}</span>
        <ChevronsUpDown size={16} />
      </Button>
      <Dialog
        open={open}
        onOpenChange={setOpen}
        title={title}
        description="Поиск включает архивные значения для исторических отчётов."
        onOpenAutoFocus={(event) => {
          event.preventDefault();
          document.getElementById(`report-filter-${kind}`)?.focus();
        }}
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          trigger.current?.focus();
        }}
      >
        <div className="stack">
          <Input
            id={`report-filter-${kind}`}
            aria-label={`Поиск: ${title}`}
            placeholder="Поиск по названию или коду"
            value={search}
            onChange={(event) => {
              setSearch(event.target.value);
              setPage(1);
            }}
          />
          <Button variant="ghost" onClick={() => choose(null)}>
            Все{value === null && <Check size={16} />}
          </Button>
          {unallocated && (
            <Button variant="ghost" onClick={() => choose({ id: 0, name: 'Не распределено' })}>
              Не распределено{value?.id === 0 && <Check size={16} />}
            </Button>
          )}
          {query.isPending ? (
            <Spinner />
          ) : query.error ? (
            <QueryError error={query.error} retry={() => void query.refetch()} />
          ) : (
            <>
              <div className="report-filter-results">
                {query.data.results.length === 0 && <p className="muted">Совпадений не найдено.</p>}
                {query.data.results.map((option) => (
                  <Button
                    variant="ghost"
                    key={option.id}
                    onClick={() => choose({ id: option.id, name: option.name })}
                  >
                    <span>
                      {option.name}
                      <small>
                        {option.code}
                        {!option.is_active ? ' · архив' : ''}
                      </small>
                    </span>
                    {value?.id === option.id && <Check size={16} />}
                  </Button>
                ))}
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
    </div>
  );
}
