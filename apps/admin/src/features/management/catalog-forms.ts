'use client';
import { api } from '@cp-time/api-client';
import { reasonField, type FormSpec } from './form-dialog';

type CatalogItem = {
  id: number;
  name: string;
  code: string;
  is_active: boolean;
  revision: number;
};

type CatalogKind = 'departments' | 'positions' | 'schedules' | 'services' | 'concessionaires' | 'work-types' | 'rate-types';

const labelMap: Record<CatalogKind, string> = {
  departments: 'Подразделение',
  positions: 'Должность',
  schedules: 'График работы',
  services: 'Сервис',
  concessionaires: 'Концедент',
  'work-types': 'Вид работы',
  'rate-types': 'Тариф',
};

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

function getArchiveEndpoint(kind: CatalogKind):
  | '/api/v1/departments/{id}/archive/'
  | '/api/v1/positions/{id}/archive/'
  | '/api/v1/work-schedules/{id}/archive/'
  | '/api/v1/directories/services/{id}/archive/'
  | '/api/v1/directories/concessionaires/{id}/archive/'
  | '/api/v1/directories/work-types/{id}/archive/'
  | '/api/v1/directories/rate-types/{id}/archive/' {
  switch (kind) {
    case 'departments': return '/api/v1/departments/{id}/archive/';
    case 'positions': return '/api/v1/positions/{id}/archive/';
    case 'schedules': return '/api/v1/work-schedules/{id}/archive/';
    case 'services': return '/api/v1/directories/services/{id}/archive/';
    case 'concessionaires': return '/api/v1/directories/concessionaires/{id}/archive/';
    case 'work-types': return '/api/v1/directories/work-types/{id}/archive/';
    case 'rate-types': return '/api/v1/directories/rate-types/{id}/archive/';
  }
}

function getRestoreEndpoint(kind: CatalogKind):
  | '/api/v1/departments/{id}/restore/'
  | '/api/v1/positions/{id}/restore/'
  | '/api/v1/work-schedules/{id}/restore/'
  | '/api/v1/directories/services/{id}/restore/'
  | '/api/v1/directories/concessionaires/{id}/restore/'
  | '/api/v1/directories/work-types/{id}/restore/'
  | '/api/v1/directories/rate-types/{id}/restore/' {
  switch (kind) {
    case 'departments': return '/api/v1/departments/{id}/restore/';
    case 'positions': return '/api/v1/positions/{id}/restore/';
    case 'schedules': return '/api/v1/work-schedules/{id}/restore/';
    case 'services': return '/api/v1/directories/services/{id}/restore/';
    case 'concessionaires': return '/api/v1/directories/concessionaires/{id}/restore/';
    case 'work-types': return '/api/v1/directories/work-types/{id}/restore/';
    case 'rate-types': return '/api/v1/directories/rate-types/{id}/restore/';
  }
}

function getUpdateEndpoint(kind: CatalogKind):
  | '/api/v1/departments/{id}/'
  | '/api/v1/positions/{id}/'
  | '/api/v1/work-schedules/{id}/'
  | '/api/v1/directories/services/{id}/'
  | '/api/v1/directories/concessionaires/{id}/'
  | '/api/v1/directories/work-types/{id}/'
  | '/api/v1/directories/rate-types/{id}/' {
  switch (kind) {
    case 'departments': return '/api/v1/departments/{id}/';
    case 'positions': return '/api/v1/positions/{id}/';
    case 'schedules': return '/api/v1/work-schedules/{id}/';
    case 'services': return '/api/v1/directories/services/{id}/';
    case 'concessionaires': return '/api/v1/directories/concessionaires/{id}/';
    case 'work-types': return '/api/v1/directories/work-types/{id}/';
    case 'rate-types': return '/api/v1/directories/rate-types/{id}/';
  }
}

function buildCreateForm(kind: CatalogKind): FormSpec {
  const title = `Новый ${labelMap[kind].toLowerCase()}`;
  const fields = baseFields(kind);
  const submit = buildSubmit(kind);
  return { title, fields, submit };
}

function buildUpdateForm(item: CatalogItem, kind: CatalogKind): FormSpec {
  const title = `Редактировать: ${item.name}`;
  const fields = updateFields(kind, item);
  const submit = buildUpdateSubmit(kind, item);
  return { title, fields, initial: initialValues(kind, item), submit };
}

function baseFields(kind: CatalogKind) {
  // Для Department и RateType — code слева, name справа
  if (kind === 'departments' || kind === 'rate-types') {
    const fields: FormSpec['fields'] = [
      { name: 'code', label: 'Код', required: true, maxLength: 40 },
      { name: 'name', label: 'Название', required: true, maxLength: 250 },
    ];

    if (kind === 'rate-types') {
      fields[0] = {
        name: 'code',
        label: 'Код',
        required: true,
        options: [
          { value: 'REGULAR', label: 'REGULAR — Работа по норме' },
          { value: 'OVERTIME', label: 'OVERTIME — Сверхурочная работа' },
          { value: 'WEEKEND_HOLIDAY', label: 'WEEKEND_HOLIDAY — Выходные и праздники' },
        ],
      };
    }

    fields.push(reasonField);
    return fields;
  }

  // Для остальных — name, description, reason
  const fields: FormSpec['fields'] = [
    { name: 'name', label: 'Название', required: true, maxLength: 250 },
  ];

  fields.splice(2, 0, { name: 'description', label: 'Описание', type: 'textarea', maxLength: 2000 });

  if (kind === 'schedules') {
    fields.splice(4, 0, {
      name: 'daily_norm_minutes',
      label: 'Норма минут в день',
      type: 'number',
      min: 1,
      max: 1440,
    });
    fields.splice(5, 0, {
      name: 'timezone',
      label: 'Часовой пояс',
      hint: 'Например: Asia/Vladivostok',
    });
  }

  fields.push(reasonField);

  return fields;
}

function updateFields(kind: CatalogKind, _item: CatalogItem) {
  const fields = baseFields(kind);
  return fields.filter((f) => f.name !== 'code');
}

function initialValues(kind: CatalogKind, item: CatalogItem) {
  const values: Record<string, string> = {
    name: item.name,
    reason: '',
  };

  if (kind !== 'departments' && kind !== 'rate-types') {
    values.description = '';
  }

  if (kind === 'schedules') {
    values.daily_norm_minutes = '';
    values.timezone = '';
  }

  return values;
}

function buildSubmit(kind: CatalogKind) {
  return async (v: Record<string, string>) => {
    const endpoint = getEndpoint(kind);
    const body: Record<string, unknown> = {
      name: v.name!,
      reason: v.reason || 'Новая операция',
    };

    // code — ручной для Department и RateType, для остальных не отправляем (генерируется на бэкенде)
    if (kind === 'departments' || kind === 'rate-types') {
      body.code = v.code!;
    }

    if (kind !== 'departments' && kind !== 'rate-types') {
      body.description = v.description || '';
    }

    if (kind === 'schedules') {
      body.daily_norm_minutes = v.daily_norm_minutes ? Number(v.daily_norm_minutes) : undefined;
      body.timezone = v.timezone || undefined;
    }

    await api.POST(endpoint, { body: body as never });
  };
}

function buildUpdateSubmit(kind: CatalogKind, item: CatalogItem) {
  return async (v: Record<string, string>) => {
    const endpoint = getUpdateEndpoint(kind);
    const body: Record<string, unknown> = {
      name: v.name!,
      expected_revision: item.revision,
      reason: v.reason || 'Новая операция',
    };

    if (kind !== 'departments' && kind !== 'rate-types') {
      body.description = v.description || '';
    }

    if (kind === 'schedules') {
      body.daily_norm_minutes = v.daily_norm_minutes ? Number(v.daily_norm_minutes) : undefined;
      body.timezone = v.timezone || undefined;
    }

    await api.PATCH(endpoint, {
      params: { path: { id: String(item.id) } },
      body: body as never,
    });
  };
}

export function archiveAction(kind: CatalogKind, item: CatalogItem) {
  return async () => {
    const endpoint = getArchiveEndpoint(kind);
    await api.POST(endpoint, {
      params: { path: { id: String(item.id) } },
      body: { expected_revision: item.revision, reason: `Архивирование ${item.name}` } as never,
    });
  };
}

export function restoreAction(kind: CatalogKind, item: CatalogItem) {
  return async () => {
    const endpoint = getRestoreEndpoint(kind);
    await api.POST(endpoint, {
      params: { path: { id: String(item.id) } },
      body: { expected_revision: item.revision, reason: `Восстановление ${item.name}` } as never,
    });
  };
}

export function createForm(kind: CatalogKind): FormSpec {
  return buildCreateForm(kind);
}

export function updateForm(kind: CatalogKind, item: CatalogItem): FormSpec {
  return buildUpdateForm(item, kind);
}

export function fetchCatalogItems(kind: CatalogKind, page: number, search: string, isActive?: boolean) {
  const endpoint = getEndpoint(kind);
  const params: Record<string, unknown> = { page, page_size: 20, search };
  if (isActive !== undefined) params.is_active = isActive;

  return api.GET(endpoint, {
    params: { query: params },
  });
}

export function resolveCatalogKind(path: string): CatalogKind | null {
  const mapping: Record<string, CatalogKind> = {
    'departments': 'departments',
    'positions': 'positions',
    'work-schedules': 'schedules',
    'directories/services': 'services',
    'directories/concessionaires': 'concessionaires',
    'directories/work-types': 'work-types',
    'directories/rate-types': 'rate-types',
  };
  return mapping[path] || null;
}
