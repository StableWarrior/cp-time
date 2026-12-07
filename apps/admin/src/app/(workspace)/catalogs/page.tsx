'use client';
import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api } from '@cp-time/api-client';
import {
  Badge,
  Button,
  DataTable,
  Drawer,
  Pagination,
  Tabs,
  type ColumnDef,
} from '@cp-time/ui';
import { Search } from 'lucide-react';
import { useUser } from '../../../components/providers';
import { QueryError } from '../../../components/api-error';
import { useDebounce } from '../../../lib/queries';
import {
  createForm,
  updateForm,
  archiveAction,
  restoreAction,
} from '../../../features/management/catalog-forms';
import { FormDialog, type FormSpec } from '../../../features/management/form-dialog';

type CatalogRow = {
  id: number;
  code: string;
  name: string;
  is_active: boolean;
  revision: number;
  updated_at: string;
  [key: string]: unknown;
};

type CatalogKind = 'departments' | 'positions' | 'schedules' | 'services' | 'concessionaires' | 'work-types' | 'rate-types';

const TABS = [
  { value: 'departments', label: 'Подразделения' },
  { value: 'positions', label: 'Должности' },
  { value: 'schedules', label: 'Графики' },
  { value: 'services', label: 'Сервисы' },
  { value: 'concessionaires', label: 'Концеденты' },
  { value: 'work-types', label: 'Виды работ' },
  { value: 'rate-types', label: 'Тарифы' },
];

function getEndpoint(kind: CatalogKind):
  | '/api/v1/departments/'
  | '/api/v1/positions/'
  | '/api/v1/work-schedules/'
  | '/api/v1/directories/services/'
  | '/api/v1/directories/concessionaires/'
  | '/api/v1/directories/work-types/'
  | '/api/v1/directories/rate-types/' {
  switch (kind) {
    case 'departments': return '/api/v1/departments/';
    case 'positions': return '/api/v1/positions/';
    case 'schedules': return '/api/v1/work-schedules/';
    case 'services': return '/api/v1/directories/services/';
    case 'concessionaires': return '/api/v1/directories/concessionaires/';
    case 'work-types': return '/api/v1/directories/work-types/';
    case 'rate-types': return '/api/v1/directories/rate-types/';
  }
}

export default function CatalogsPage() {
  const user = useUser();
  const admin = user.roles.includes('ADMIN');
  const [activeTab, setActiveTab] = useState<CatalogKind>('departments');
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState('');
  const debounced = useDebounce(search);
  const [selected, setSelected] = useState<CatalogRow | null>(null);
  const [form, setForm] = useState<FormSpec | null>(null);
  const [archiveConfirm, setArchiveConfirm] = useState<CatalogRow | null>(null);

  const query = useQuery({
    queryKey: [user.id, 'catalogs', activeTab, page, debounced],
    queryFn: async ({ signal }) => {
      const endpoint = getEndpoint(activeTab);
      const { data } = await api.GET(endpoint, {
        signal,
        params: { query: { page, page_size: 20, search: debounced } },
      });
      if (!data) throw new Error('Пустой ответ сервера');
      return data;
    },
  });

  const columns: ColumnDef<CatalogRow>[] = [
    {
      id: 'code',
      header: 'Код',
      cell: ({ row }) => <strong>{row.original.code}</strong>,
    },
    {
      id: 'name',
      header: 'Название',
      cell: ({ row }) => (
        <Button variant="ghost" className="person-cell" onClick={() => setSelected(row.original)}>
          {row.original.name}
        </Button>
      ),
    },
    {
      id: 'status',
      header: 'Статус',
      cell: ({ row }) => (
        <Badge tone={row.original.is_active ? 'success' : 'neutral'}>
          {row.original.is_active ? 'Активен' : 'Архив'}
        </Badge>
      ),
    },
    {
      id: 'updated',
      header: 'Обновлён',
      cell: ({ row }) =>
        row.original.updated_at
          ? new Intl.DateTimeFormat('ru-RU', {
              dateStyle: 'short',
              timeZone: 'Asia/Vladivostok',
            }).format(new Date(row.original.updated_at as string))
          : '—',
    },
  ];

  const handleCreate = () => {
    setForm(createForm(activeTab));
  };

  const handleEdit = (item: CatalogRow) => {
    setForm(updateForm(activeTab, item));
  };

  const handleArchive = (item: CatalogRow) => {
    setArchiveConfirm(item);
  };

  const confirmArchive = async () => {
    if (!archiveConfirm) return;
    await archiveAction(activeTab, archiveConfirm)();
    setArchiveConfirm(null);
    void query.refetch();
  };

  return (
    <div className="stack-lg">
      <div className="page-heading">
        <div>
          <h1>Справочники</h1>
          <p>Подразделения, должности, графики и другие справочные данные.</p>
        </div>
        {admin && <Button onClick={handleCreate}>Создать</Button>}
      </div>

      <Tabs
        tabs={TABS.map((tab) => ({
          ...tab,
          content: (
            <section className="panel">
              <div className="table-toolbar">
                <div className="search-field">
                  <Search size={17} />
                  <input
                    aria-label="Поиск"
                    placeholder="Поиск по коду или названию"
                    value={search}
                    onChange={(e) => {
                      setSearch(e.target.value);
                      setPage(1);
                    }}
                    className="ui-input"
                  />
                </div>
              </div>
              {query.error ? (
                <QueryError error={query.error} retry={() => void query.refetch()} />
              ) : (
                <>
                  <DataTable
                    label={TABS.find((t) => t.value === activeTab)?.label || ''}
                    columns={columns}
                    data={query.data?.results as CatalogRow[]}
                    rowId={(r) => String(r.id)}
                    loading={query.isPending}
                    emptyTitle={search ? 'Записей не найдено' : 'Записей пока нет'}
                    emptyDescription="Создайте первую запись кнопкой выше."
                  />
                  <Pagination
                    page={page}
                    pageSize={20}
                    count={query.data?.count || 0}
                    onPageChange={setPage}
                    busy={query.isFetching}
                  />
                </>
              )}
            </section>
          ),
        }))}
        value={activeTab}
        onValueChange={(value: string) => {
          setActiveTab(value as CatalogKind);
          setPage(1);
          setSearch('');
        }}
      />

      <Drawer
        open={!!selected}
        title="Свойства записи"
        onOpenChange={(open) => {
          if (!open) setSelected(null);
        }}
      >
        {selected && (
          <div className="stack-lg">
            <div className="employee-title">
              <div>
                <h2>{selected.name}</h2>
                <p className="muted">Код: {selected.code}</p>
              </div>
            </div>
            <Badge tone={selected.is_active ? 'success' : 'neutral'}>
              {selected.is_active ? 'Активен' : 'Архив'}
            </Badge>
            <dl className="details">
              <dt>Обновлено</dt>
              <dd>
                {selected.updated_at
                  ? new Intl.DateTimeFormat('ru-RU', {
                      dateStyle: 'medium',
                      timeStyle: 'short',
                      timeZone: 'Asia/Vladivostok',
                    }).format(new Date(selected.updated_at as string))
                  : '—'}
              </dd>
              <dt>Версия</dt>
              <dd>{selected.revision}</dd>
            </dl>
            {admin && (
              <div className="management-actions">
                <Button variant="secondary" onClick={() => handleEdit(selected)}>
                  Изменить
                </Button>
                {selected.is_active ? (
                  <Button variant="secondary" onClick={() => handleArchive(selected)}>
                    Архивировать
                  </Button>
                ) : (
                  <Button variant="secondary" onClick={async () => {
                    await restoreAction(activeTab, selected)();
                    setSelected(null);
                    void query.refetch();
                  }}>
                    Восстановить
                  </Button>
                )}
              </div>
            )}
          </div>
        )}
      </Drawer>

      {form && <FormDialog spec={form} onClose={() => setForm(null)} />}

      {archiveConfirm && (
        <div className="stack">
          <p>Архивировать «{archiveConfirm.name}»?</p>
          <div className="management-actions">
            <Button variant="secondary" onClick={() => setArchiveConfirm(null)}>
              Отмена
            </Button>
            <Button variant="danger" onClick={confirmArchive}>
              Архивировать
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
