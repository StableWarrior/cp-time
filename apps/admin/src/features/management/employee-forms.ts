import { api, type components } from '@cp-time/api-client';
import { reasonField, type FormSpec } from './form-dialog';
import { businessDate } from '@cp-time/shared/dates';
type Employee = components['schemas']['Employee'];
type Person = components['schemas']['NaturalPerson'];

export async function loadPerson(id: number): Promise<Person> {
  const { data } = await api.GET('/api/v1/people/{id}/', { params: { path: { id: String(id) } } });
  if (!data) throw new Error('Не удалось загрузить данные физического лица.');
  return data;
}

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

export function editEmployeeForm(employee: Employee, person: Person): FormSpec {
  const assignment = employee.assignment;
  const departmentId = assignment ? String(assignment.department_id) : '';
  const positionId = assignment ? String(assignment.position_id) : '';
  const assignmentChanged = (v: Record<string, string>) =>
    (v.department_id || '') !== departmentId || (v.position_id || '') !== positionId;
  return {
    title: 'Изменение сотрудника',
    description: `${employee.full_name} · № ${employee.personnel_number}`,
    initial: {
      last_name: person.last_name,
      first_name: person.first_name,
      middle_name: person.middle_name,
      personnel_number: employee.personnel_number,
      notes: employee.notes || '',
      department_id: departmentId,
      department_id_label: assignment?.department_name || '',
      position_id: positionId,
      position_id_label: assignment?.position_name || '',
      effective_from: businessDate(),
    },
    fields: [
      { name: 'last_name', label: 'Фамилия', required: true, maxLength: 100 },
      { name: 'first_name', label: 'Имя', required: true, maxLength: 100 },
      { name: 'middle_name', label: 'Отчество', maxLength: 100 },
      { name: 'personnel_number', label: 'Табельный номер', required: true, maxLength: 40 },
      { name: 'department_id', label: 'Подразделение', type: 'lookup', lookup: 'departments', required: true },
      { name: 'position_id', label: 'Должность', type: 'lookup', lookup: 'positions', required: true },
      {
        name: 'effective_from',
        label: 'Перевод действует с',
        type: 'date',
        required: true,
        hint: 'С этой даты сотрудник числится в новом подразделении или должности. Если за эти даты уже есть записи времени, сервер откажет.',
        show: assignmentChanged,
      },
      { name: 'notes', label: 'Описание', type: 'textarea', maxLength: 2000 },
      reasonField,
    ],
    submit: async (v) => {
      const reason = v.reason || 'Изменение данных сотрудника';
      const employeeChanged =
        v.personnel_number !== employee.personnel_number || (v.notes ?? '') !== (employee.notes || '');
      const personChanged =
        v.last_name !== person.last_name ||
        v.first_name !== person.first_name ||
        (v.middle_name ?? '') !== person.middle_name;
      if (!assignmentChanged(v) && !employeeChanged && !personChanged) {
        throw new Error('Ничего не изменено.');
      }
      // Операции независимы на сервере, поэтому выполняются по очереди. Сначала перевод,
      // потому что он чаще всего отклоняется (есть записи времени за выбранные даты).
      let revision = employee.revision;
      if (assignmentChanged(v)) {
        const { data } = await api.POST('/api/v1/employees/{id}/transfer/', {
          params: { path: { id: String(employee.id) } },
          body: {
            effective_from: v.effective_from!,
            department_id: Number(v.department_id),
            position_id: Number(v.position_id),
            ...(assignment?.schedule_id ? { schedule_id: assignment.schedule_id } : {}),
            expected_revision: revision,
            reason,
          },
        });
        if (data) revision = data.revision;
      }
      if (employeeChanged) {
        const { data } = await api.PATCH('/api/v1/employees/{id}/', {
          params: { path: { id: String(employee.id) } },
          body: {
            personnel_number: v.personnel_number!,
            notes: v.notes ?? '',
            expected_revision: revision,
            reason,
          },
        });
        if (data) revision = data.revision;
      }
      if (personChanged) {
        await api.PATCH('/api/v1/people/{id}/', {
          params: { path: { id: String(person.id) } },
          body: {
            last_name: v.last_name!,
            first_name: v.first_name!,
            middle_name: v.middle_name ?? '',
            expected_revision: person.revision,
            reason,
          },
        });
      }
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
