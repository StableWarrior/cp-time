import { api, type components } from '@cp-time/api-client';
import { reasonField, type FormSpec } from './form-dialog';
import { businessDate } from '@cp-time/shared/dates';
type Employee = components['schemas']['Employee'];
export function onboardForm(): FormSpec {
  return {
    title: 'Новый сотрудник',
    description: 'Карточка, назначение и новая учётная запись сохраняются вместе.',
    initial: { person_mode: 'new', account_mode: 'new', start_date: businessDate() },
    fields: [
      {
        name: 'person_mode',
        label: 'Физическое лицо',
        type: 'select',
        required: true,
        options: [
          { value: 'new', label: 'Новое физлицо' },
          { value: 'existing', label: 'Уже есть в системе' },
        ],
      },
      {
        name: 'person_id',
        label: 'Существующее физлицо',
        type: 'lookup',
        lookup: 'people',
        required: true,
        show: (v) => v.person_mode === 'existing',
      },
      {
        name: 'person.last_name',
        label: 'Фамилия',
        required: true,
        maxLength: 100,
        show: (v) => v.person_mode === 'new',
      },
      {
        name: 'person.first_name',
        label: 'Имя',
        required: true,
        maxLength: 100,
        show: (v) => v.person_mode === 'new',
      },
      {
        name: 'person.middle_name',
        label: 'Отчество',
        maxLength: 100,
        show: (v) => v.person_mode === 'new',
      },
      { name: 'personnel_number', label: 'Табельный номер', required: true, maxLength: 40 },
      { name: 'start_date', label: 'Дата приёма', type: 'date', required: true },
      {
        name: 'department_id',
        label: 'Подразделение',
        type: 'lookup',
        lookup: 'departments',
        required: true,
      },
      {
        name: 'position_id',
        label: 'Должность',
        type: 'lookup',
        lookup: 'positions',
        required: true,
      },
      {
        name: 'account_mode',
        label: 'Доступ сотрудника',
        type: 'select',
        required: true,
        options: [
          { value: 'new', label: 'Создать учётную запись' },
          { value: 'existing', label: 'Привязать существующую' },
          { value: 'none', label: 'Пока без доступа' },
        ],
      },
      {
        name: 'account.username',
        label: 'Логин сотрудника',
        required: true,
        maxLength: 150,
        show: (v) => v.account_mode === 'new',
      },
      {
        name: 'account.email',
        label: 'Email сотрудника',
        type: 'email',
        required: true,
        show: (v) => v.account_mode === 'new',
      },
      {
        name: 'account.password',
        label: 'Пароль сотрудника',
        type: 'password',
        required: true,
        hint: 'Не короче 8 символов. Пароль не сохраняется в журнале действий.',
        show: (v) => v.account_mode === 'new',
      },
      {
        name: 'user_id',
        label: 'Учётная запись',
        type: 'lookup',
        lookup: 'users',
        unlinked: true,
        required: true,
        show: (v) => v.account_mode === 'existing',
      },
      reasonField,
    ],
    submit: async (v) => {
      await api.POST('/api/v1/employees/onboard/', {
        body: {
          personnel_number: v.personnel_number!,
          start_date: v.start_date!,
          department_id: Number(v.department_id),
          position_id: Number(v.position_id),
          reason: v.reason || 'Новая операция',
          ...(v.person_mode === 'existing'
            ? { person_id: Number(v.person_id) }
            : {
                person: {
                  last_name: v['person.last_name']!,
                  first_name: v['person.first_name']!,
                  middle_name: v['person.middle_name'] || '',
                },
              }),
          ...(v.account_mode === 'new'
            ? {
                account: {
                  username: v['account.username']!,
                  email: v['account.email']!,
                  password: v['account.password']!,
                },
              }
            : v.account_mode === 'existing'
              ? { user_id: Number(v.user_id) }
              : {}),
        },
      });
    },
  };
}
export function linkAccountForm(employee: Employee): FormSpec {
  return {
    title: 'Учётная запись сотрудника',
    description: `${employee.full_name} · № ${employee.personnel_number}. При изменении привязки действующие сеансы будут завершены.`,
    initial: { user_id: employee.user_id ? String(employee.user_id) : '' },
    fields: [
      {
        name: 'user_id',
        label: 'Учётная запись',
        type: 'lookup',
        lookup: 'users',
        unlinked: true,
        hint: 'Выберите свободную учётку или снимите выбор, чтобы отключить привязку.',
      },
      reasonField,
    ],
    submit: async (v) => {
      await api.POST('/api/v1/employees/{id}/set-user/', {
        params: { path: { id: String(employee.id) } },
        body: {
          user_id: v.user_id ? Number(v.user_id) : null,
          expected_revision: employee.revision,
          reason: v.reason || 'Новая операция',
        },
      });
    },
  };
}

export function dismissForm(employee: Employee): FormSpec {
  return {
    title: 'Увольнение сотрудника',
    description: `${employee.full_name} · № ${employee.personnel_number}`,
    initial: { end_date: employee.end_date || '' },
    fields: [
      { name: 'end_date', label: 'Последний рабочий день', type: 'date', required: true },
      reasonField,
    ],
    submit: async (v) => {
      await api.PATCH('/api/v1/employees/{id}/', {
        params: { path: { id: String(employee.id) } },
        body: {
          end_date: v.end_date ?? null,
          expected_revision: employee.revision,
          reason: v.reason || 'Увольнение',
        },
      });
    },
  };
}
