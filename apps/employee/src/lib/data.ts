import { useQuery, type QueryClient } from '@tanstack/react-query';
import { api, ApiError, type components } from '@cp-time/api-client';
import { useUser } from '@cp-time/shared/session';
import { businessDate, monthEnd } from '@cp-time/shared/dates';

export type Entry = components['schemas']['Entry'];
export type Day = components['schemas']['Day'];
export type Sheet = components['schemas']['Timesheet'];
export type Preview = components['schemas']['Preview'];
export const employeeKey = ['employee-app'] as const;
export function requireData<T>(data: T | undefined): T {
  if (data === undefined) throw new Error('Сервер вернул пустой ответ.');
  return data;
}
export { label, duration, decimal } from '@cp-time/shared/format';
export function useEmployee() {
  const user = useUser();
  return useQuery({
    queryKey: [...employeeKey, 'person', user.employee_id],
    enabled: user.employee_id !== null,
    queryFn: async ({ signal }) =>
      requireData(
        (
          await api.GET('/api/v1/employees/{id}/', {
            params: { path: { id: String(user.employee_id!) } },
            signal,
          })
        ).data,
      ),
  });
}
export function useDay(work_date: string, enabled = true) {
  const user = useUser();
  return useQuery({
    queryKey: [...employeeKey, user.employee_id, 'day', work_date],
    enabled,
    queryFn: async ({ signal }) =>
      requireData(
        (
          await api.GET('/api/v1/time-entries/day/', {
            params: { query: { work_date } },
            signal,
          })
        ).data,
      ),
  });
}
export function useEntries(work_date: string, page = 1) {
  const user = useUser();
  return useQuery({
    queryKey: [...employeeKey, user.employee_id, 'entries', work_date, page],
    queryFn: async ({ signal }) =>
      requireData(
        (
          await api.GET('/api/v1/time-entries/me/', {
            params: { query: { work_date, page, page_size: 20 } },
            signal,
          })
        ).data,
      ),
  });
}
export function useMonth(month: string) {
  const user = useUser();
  return useQuery({
    queryKey: [...employeeKey, user.employee_id, 'month', month],
    queryFn: async ({ signal }) => {
      const periods = requireData(
        (await api.GET('/api/v1/periods/', { params: { query: { month } }, signal })).data,
      );
      const period = periods.results[0] ?? null;
      if (!period) return { period: null, sheet: null };
      const sheets = requireData(
        (
          await api.GET('/api/v1/timesheets/', {
            params: { query: { period_id: period.id, employee_id: user.employee_id! } },
            signal,
          })
        ).data,
      );
      return { period, sheet: sheets.results[0] ?? null };
    },
  });
}
export function usePreview(month: string) {
  const user = useUser();
  return useQuery({
    queryKey: [...employeeKey, user.employee_id, 'preview', month],
    queryFn: async ({ signal }) =>
      requireData(
        (
          await api.GET('/api/v1/calculations/preview/', {
            params: { query: { date_from: month, date_to: monthEnd(month) } },
            signal,
          })
        ).data,
      ),
  });
}
export function useWriteAccess(date: string) {
  const employee = useEmployee();
  const month = useMonth(`${date.slice(0, 7)}-01`);
  let reason = '';
  if (employee.isPending || month.isPending) reason = 'Проверяем доступ к записи…';
  else if (employee.error || month.error) reason = 'Не удалось проверить доступ. Обновите данные.';
  else if (!employee.data?.is_active) reason = 'Карточка сотрудника неактивна.';
  else if (date > businessDate()) reason = 'Будущую дату заполнить нельзя.';
  else if (
    date < employee.data.start_date ||
    (employee.data.end_date && date > employee.data.end_date)
  )
    reason = 'Дата вне периода работы сотрудника.';
  else if (!month.data?.period) reason = 'Период ещё не открыт. Обратитесь к администратору.';
  else if (month.data.period.status === 'CLOSED')
    reason = 'Период закрыт. Доступен только просмотр.';
  else if (month.data?.sheet && !['DRAFT', 'RETURNED'].includes(month.data.sheet.status))
    reason = 'Табель отправлен на согласование. Доступен только просмотр.';
  return { allowed: !reason, reason, month, employee };
}
export async function refreshWork(client: QueryClient) {
  await client.invalidateQueries({ queryKey: employeeKey });
}
export function uncertain(error: unknown) {
  return !(error instanceof ApiError) || error.status >= 500;
}
export function errorText(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 409)
      return 'Данные уже изменились. Обновите их перед повторной попыткой. Ваш ввод сохранён в форме.';
    return error.message;
  }
  return 'Не удалось связаться с сервером. Проверьте подключение.';
}
