'use client';
import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api, type components } from '@cp-time/api-client';
import {
  Avatar,
  Badge,
  Button,
  ConfirmDialog,
  DataTable,
  Drawer,
  Input,
  Pagination,
  Select,
  toast,
  type ColumnDef,
} from '@cp-time/ui';
import { Search } from 'lucide-react';
import { FormDialog, type FormSpec } from '../../../features/management/form-dialog';
import {
  onboardForm,
  linkAccountForm,
  dismissForm,
  editEmployeeForm,
  loadPerson,
} from '../../../features/management/employee-forms';
import { useUser } from '../../../components/providers';
import { QueryError } from '../../../components/api-error';
import { useDebounce } from '../../../lib/queries';
type Employee = components['schemas']['Employee'];
export default function EmployeesPage() {
  const user = useUser();
  const [form, setForm] = useState<FormSpec | null>(null);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState('');
  const debounced = useDebounce(search);
  const [active, setActive] = useState('active');
  const [selected, setSelected] = useState<Employee | null>(null);
  const query = useQuery({
    queryKey: [user.id, 'employees', page, debounced, active],
    queryFn: async ({ signal }) => {
      const { data } = await api.GET('/api/v1/employees/', {
        signal,
        params: {
          query: {
            page,
            page_size: 20,
            search: debounced,
            ...(active !== 'all' ? { is_active: active === 'active' } : {}),
          },
        },
      });
      if (!data) throw new Error('Пустой ответ сервера');
      return data;
    },
  });
  const columns: ColumnDef<Employee>[] = [
    {
      id: 'name',
      header: 'Сотрудник',
      cell: ({ row }) => (
        <Button variant="ghost" className="person-cell" onClick={() => setSelected(row.original)}>
          <Avatar name={row.original.full_name} />
          <span>
            {row.original.full_name}
            <small>№ {row.original.personnel_number}</small>
          </span>
        </Button>
      ),
    },
    {
      id: 'position',
      header: 'Должность',
      cell: ({ row }) => row.original.assignment?.position_name || '—',
    },
    {
      id: 'department',
      header: 'Подразделение',
      cell: ({ row }) => row.original.assignment?.department_name || '—',
    },
    {
      id: 'status',
      header: 'Статус',
      cell: ({ row }) => (
        <Badge tone={row.original.is_active ? 'success' : 'neutral'}>
          {row.original.is_active ? 'Активен' : 'В архиве'}
        </Badge>
      ),
    },
  ];
  return (
    <div className="stack-lg">
      <div className="page-heading">
        <div>
          <h1>Сотрудники</h1>
          <p>Команда и актуальные назначения.</p>
        </div>
        <div className="management-actions">
          {query.data && <Badge>{query.data.count} сотрудников</Badge>}
          {user.roles.includes('ADMIN') && (
            <Button onClick={() => setForm(onboardForm())}>Добавить сотрудника</Button>
          )}
        </div>
      </div>
      <section className="panel">
        <div className="table-toolbar">
          <div className="search-field">
            <Search size={17} />
            <Input
              aria-label="Поиск сотрудников"
              placeholder="Поиск по имени или номеру"
              value={search}
              onChange={(event) => {
                setSearch(event.target.value);
                setPage(1);
              }}
            />
          </div>
          <div className="filter-select">
            <Select
              label="Статус сотрудника"
              value={active}
              onValueChange={(value) => {
                setActive(value);
                setPage(1);
              }}
              options={[
                { value: 'active', label: 'Активные' },
                { value: 'archived', label: 'Архив' },
                { value: 'all', label: 'Все сотрудники' },
              ]}
            />
          </div>
        </div>
        {query.error ? (
          <div className="panel-body">
            <QueryError
              error={query.error}
              retry={() => {
                void query.refetch();
              }}
            />
          </div>
        ) : (
          <>
            <DataTable
              data={query.data?.results ?? []}
              columns={columns}
              rowId={(row) => String(row.id)}
              label="Сотрудники"
              loading={query.isPending}
              emptyTitle={search ? 'Сотрудники не найдены' : 'Сотрудников пока нет'}
              emptyDescription={
                search
                  ? 'Попробуйте другое имя или табельный номер.'
                  : 'Здесь появятся сотрудники, доступные вашей роли.'
              }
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
        title="Карточка сотрудника"
        open={!!selected}
        onOpenChange={(open) => {
          if (!open) setSelected(null);
        }}
      >
        {selected && (
          <div className="stack-lg">
            <div className="employee-title">
              <Avatar name={selected.full_name} />
              <div>
                <h2>{selected.full_name}</h2>
                <p className="muted">Табельный номер {selected.personnel_number}</p>
              </div>
            </div>
            <dl className="details">
              <dt>Подразделение</dt>
              <dd>{selected.assignment?.department_name || 'Не назначено'}</dd>
              <dt>Должность</dt>
              <dd>{selected.assignment?.position_name || 'Не назначена'}</dd>
              <dt>Дата приёма</dt>
              <dd>{selected.start_date}</dd>
              <dt>Дата окончания работы</dt>
              <dd>{selected.end_date || 'Не указана'}</dd>
              <dt>Статус</dt>
              <dd>{selected.is_active ? 'Активен' : 'В архиве'}</dd>
            </dl>
            {selected.notes && <p>{selected.notes}</p>}
            {user.roles.includes('ADMIN') && (
              <div className="stack">
                <p>
                  {selected.user_id ? 'Учётная запись привязана.' : 'Учётная запись не привязана.'}
                </p>
                {selected.is_active && (
                  <Button
                    variant="secondary"
                    onClick={async () => {
                      try {
                        const person = await loadPerson(selected.person_id);
                        setForm(editEmployeeForm(selected, person));
                      } catch (cause) {
                        toast.error(
                          cause instanceof Error ? cause.message : 'Не удалось открыть форму.',
                        );
                      }
                    }}
                  >
                    Изменить
                  </Button>
                )}
                <Button variant="secondary" onClick={() => setForm(linkAccountForm(selected))}>
                  Привязать учётку
                </Button>
                {selected.is_active && (
                  <Button variant="secondary" onClick={() => setForm(dismissForm(selected))}>
                    {selected.end_date ? 'Изменить дату увольнения' : 'Уволить'}
                  </Button>
                )}
                {selected.is_active && selected.end_date && (
                  <ConfirmDialog
                    title={`Архивировать: ${selected.full_name}?`}
                    description="Убедитесь, что табель за последний месяц уже отправлен."
                    confirmLabel="Архивировать"
                    danger
                    trigger={<Button variant="secondary">Архивировать</Button>}
                    onConfirm={async () => {
                      await api.POST('/api/v1/employees/{id}/archive/', {
                        params: { path: { id: String(selected.id) } },
                        body: { expected_revision: selected.revision, reason: 'Архивирование после увольнения' },
                      });
                      setSelected(null);
                      void query.refetch();
                    }}
                  />
                )}
              </div>
            )}
          </div>
        )}
      </Drawer>
      {form && (
        <FormDialog spec={form} onClose={() => setForm(null)} onSuccess={() => setSelected(null)} />
      )}
    </div>
  );
}
