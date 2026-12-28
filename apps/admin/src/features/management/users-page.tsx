'use client';
import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api, type components } from '@cp-time/api-client';
import {
  Badge,
  Button,
  DataTable,
  Drawer,
  EmptyState,
  Input,
  Pagination,
  Spinner,
  type ColumnDef,
} from '@cp-time/ui';
import { useUser } from '../../components/providers';
import { QueryError } from '../../components/api-error';
import { useDebounce } from '../../lib/queries';
import { FormDialog, reasonField, type FormField, type FormSpec, type Values } from './form-dialog';
import type { ScopeValue } from './scopes-editor';
type Account = components['schemas']['User'];
export const roleLabels = {
  EMPLOYEE: 'Сотрудник',
  MANAGER: 'Руководитель',
  ACCOUNTANT: 'Бухгалтер',
  ADMIN: 'Администратор',
} as const;
type Role = keyof typeof roleLabels;
const roleFields: FormField[] = Object.entries(roleLabels)
  .filter(([role]) => role !== 'ACCOUNTANT')
  .map(([role, label]) => ({
    name: `role_${role}`,
    label,
    type: 'checkbox',
  }));
const chosenRoles = (v: Values) =>
  (Object.keys(roleLabels) as Role[]).filter((role) => v[`role_${role}`] === 'true');
export function UsersPage() {
  const user = useUser();
  const admin = user.roles.includes('ADMIN');
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState('');
  const debounced = useDebounce(search);
  const [selected, setSelected] = useState<number | null>(null);
  const [form, setForm] = useState<FormSpec | null>(null);
  const query = useQuery({
    queryKey: [user.id, 'accounts', page, debounced],
    enabled: admin,
    queryFn: async ({ signal }) => {
      const { data } = await api.GET('/api/v1/users/', {
        signal,
        params: { query: { page, page_size: 20, search: debounced } },
      });
      if (!data) throw new Error('Пустой ответ сервера');
      return data;
    },
  });
  const access = useQuery({
    queryKey: [user.id, 'account-access', selected],
    enabled: admin && selected !== null,
    queryFn: async ({ signal }) => {
      const { data } = await api.GET('/api/v1/users/{id}/access/', {
        signal,
        params: { path: { id: String(selected) } },
      });
      if (!data) throw new Error('Пустой ответ сервера');
      return data;
    },
  });
  if (!admin)
    return (
      <EmptyState
        title="Раздел доступен администратору"
        description="Управление учётными записями требует роли администратора."
      />
    );
  const create = () =>
    setForm({
      title: 'Новая учётная запись',
      description: 'Создайте доступ. Привязать учётку к сотруднику можно в его карточке.',
      initial: { role_EMPLOYEE: 'true' },
      fields: [
        { name: 'username', label: 'Логин', required: true, maxLength: 150 },
        { name: 'email', label: 'Email', type: 'email', required: true },
        {
          name: 'password',
          label: 'Пароль',
          type: 'password',
          required: true,
          hint: 'Не короче 8 символов; не используйте распространённый пароль.',
        },
        ...roleFields,
        reasonField,
      ],
      submit: async (v) => {
        await api.POST('/api/v1/users/', {
          body: {
            username: v.username!,
            email: v.email!,
            password: v.password!,
            roles: chosenRoles(v),
            reason: v.reason || 'Новая операция',
          },
        });
      },
    });
  const columns: ColumnDef<Account>[] = [
    {
      id: 'name',
      header: 'Учётная запись',
      cell: ({ row }) => (
        <Button
          variant="ghost"
          className="person-cell"
          onClick={() => setSelected(row.original.id)}
        >
          <span>
            {row.original.username}
            <small>{row.original.email}</small>
          </span>
        </Button>
      ),
    },
    {
      id: 'roles',
      header: 'Роли',
      cell: ({ row }) => row.original.roles.map((r) => roleLabels[r]).join(', '),
    },
    {
      id: 'linked',
      header: 'Профиль сотрудника',
      cell: ({ row }) => (row.original.employee_id ? 'Связан' : 'Не привязан'),
    },
    {
      id: 'status',
      header: 'Доступ',
      cell: ({ row }) => (
        <Badge tone={row.original.is_active ? 'success' : 'neutral'}>
          {row.original.is_active ? 'Активен' : 'Заблокирован'}
        </Badge>
      ),
    },
  ];
  const account = access.data?.user;
  const mutate = (kind: 'roles' | 'profile' | 'active' | 'scopes' | 'reopen') => {
    if (!account) return;
    const titles = {
      roles: 'Изменить роли',
      profile: 'Изменить учётную запись',
      active: account.is_active ? 'Заблокировать учётку' : 'Разблокировать учётку',
      scopes: 'Область руководителя',
      reopen: 'Право повторного открытия месяца',
    };
    const fields: FormField[] =
      kind === 'roles'
        ? roleFields
        : kind === 'profile'
          ? [
              { name: 'username', label: 'Логин', required: true, maxLength: 150 },
              { name: 'email', label: 'Email', type: 'email', required: true },
              {
                name: 'password',
                label: 'Новый пароль',
                type: 'password',
                hint: 'Оставьте пустым, чтобы не менять пароль.',
              },
            ]
          : kind === 'scopes'
            ? [{ name: 'scopes', label: 'Подразделения', type: 'scopes' }]
            : kind === 'reopen'
              ? [
                  {
                    name: 'allowed',
                    label: 'Разрешить повторное открытие закрытого месяца',
                    type: 'checkbox',
                  },
                ]
              : [];
    setForm({
      title: titles[kind],
      description:
        kind === 'profile'
          ? `Учётная запись: ${account.username}. Смена пароля завершает действующие сеансы этого пользователя.`
          : `Учётная запись: ${account.username}. Изменение доступа завершает действующие сеансы этого пользователя.`,
      fields: [...fields, reasonField],
      initial: {
        username: account.username,
        email: account.email,
        ...Object.fromEntries(account.roles.map((r) => [`role_${r}`, 'true'])),
        scopes: JSON.stringify(access.data!.scopes),
        allowed: String(account.can_reopen_period),
      },
      submit: async (v) => {
        const params = { path: { id: String(account.id) } };
        const base = { expected_revision: account.revision, reason: v.reason || 'Новая операция' };
        if (kind === 'roles')
          await api.POST('/api/v1/users/{id}/set-roles/', {
            params,
            body: { ...base, roles: chosenRoles(v) },
          });
        else if (kind === 'profile') {
          const changes = {
            ...(v.username !== account.username ? { username: v.username! } : {}),
            ...(v.email !== account.email ? { email: v.email! } : {}),
            ...(v.password ? { password: v.password } : {}),
          };
          if (!Object.keys(changes).length) throw new Error('Ничего не изменено.');
          await api.POST('/api/v1/users/{id}/set-profile/', {
            params,
            body: { ...base, ...changes },
          });
        }
        else if (kind === 'active')
          await api.POST('/api/v1/users/{id}/set-active/', {
            params,
            body: { ...base, is_active: !account.is_active },
          });
        else if (kind === 'reopen')
          await api.POST('/api/v1/users/{id}/set-period-reopen/', {
            params,
            body: { ...base, allowed: v.allowed === 'true' },
          });
        else
          await api.POST('/api/v1/users/{id}/set-scopes/', {
            params,
            body: {
              ...base,
              scopes: (JSON.parse(v.scopes || '[]') as ScopeValue[]).map((r) => ({
                department_id: r.department_id,
                include_descendants: r.include_descendants,
              })),
            },
          });
      },
    });
  };
  return (
    <div className="stack-lg">
      <div className="page-heading">
        <div>
          <h1>Пользователи и доступ</h1>
          <p>Учётные записи, роли и подразделения руководителей.</p>
        </div>
        <Button onClick={create}>Создать учётку</Button>
      </div>
      <section className="panel">
        <div className="table-toolbar">
          <Input
            aria-label="Поиск учётных записей"
            placeholder="Логин или email"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
          />
        </div>
        {query.error ? (
          <QueryError error={query.error} retry={() => void query.refetch()} />
        ) : (
          <>
            <DataTable
              label="Учётные записи"
              columns={columns}
              data={query.data?.results || []}
              rowId={(r) => String(r.id)}
              loading={query.isPending}
              emptyTitle="Учётные записи не найдены"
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
      <Drawer
        open={selected !== null}
        title="Доступ пользователя"
        onOpenChange={(v) => {
          if (!v) setSelected(null);
        }}
      >
        {access.isPending ? (
          <Spinner />
        ) : access.error ? (
          <QueryError error={access.error} retry={() => void access.refetch()} />
        ) : (
          account && (
            <div className="stack-lg">
              <h2>{account.username}</h2>
              <p>{account.email}</p>
              <p>{account.roles.map((r) => roleLabels[r]).join(', ')}</p>
              <p>
                {account.employee_id
                  ? 'Профиль сотрудника связан.'
                  : 'Профиль не привязан. Откройте карточку сотрудника для привязки.'}
              </p>
              <div className="management-actions">
                <Button
                  variant="secondary"
                  disabled={access.isFetching}
                  onClick={() => mutate('roles')}
                >
                  Изменить роли
                </Button>
                <Button
                  variant="secondary"
                  disabled={access.isFetching}
                  onClick={() => mutate('profile')}
                >
                  Изменить
                </Button>
                <Button
                  variant={account.is_active ? 'danger' : 'secondary'}
                  disabled={access.isFetching}
                  onClick={() => mutate('active')}
                >
                  {account.is_active ? 'Заблокировать' : 'Разблокировать'}
                </Button>
              </div>
              {account.roles.some((r) => r === 'ADMIN' || r === 'MANAGER') && (
                <section className="stack">
                  <h3>Подразделения руководителя</h3>
                  {access.data!.scopes.length ? (
                    <ul>
                      {access.data!.scopes.map((s) => (
                        <li key={s.department_id}>
                          {s.department_name}
                          {s.include_descendants ? ' и дочерние подразделения' : ''}
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="muted">Подразделения не назначены.</p>
                  )}
                  <Button
                    variant="secondary"
                    disabled={access.isFetching}
                    onClick={() => mutate('scopes')}
                  >
                    Изменить область
                  </Button>
                </section>
              )}
              {account.roles.some((r) => r === 'ADMIN' || r === 'ACCOUNTANT') && (
                <Button
                  variant="secondary"
                  disabled={access.isFetching}
                  onClick={() => mutate('reopen')}
                >
                  Право повторного открытия
                </Button>
              )}
            </div>
          )
        )}
      </Drawer>
      {form && <FormDialog spec={form} onClose={() => setForm(null)} />}
    </div>
  );
}
