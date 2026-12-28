import { useQuery } from '@tanstack/react-query';
import { api } from '@cp-time/api-client';
import { isWeekend } from './dates';

export type DayCalendar = { year: number | null; days_off: string[]; working_days: string[] };

/** Нерабочий ли день: праздники и переносы из файла календаря, иначе суббота и воскресенье. */
export function isDayOff(calendar: DayCalendar | undefined, value: string) {
  if (!value) return false;
  if (calendar?.days_off.includes(value)) return true;
  if (calendar?.working_days.includes(value)) return false;
  return isWeekend(value);
}

/** Календарь с сервера. Пока он не загружен или недоступен, считаются только выходные. */
export function useCalendar() {
  return useQuery({
    queryKey: ['calendar'],
    staleTime: 60 * 60 * 1000,
    retry: false,
    queryFn: async ({ signal }) => {
      const { data } = await api.GET('/api/v1/calendar/', { signal });
      if (!data) throw new Error('Пустой ответ сервера');
      return data;
    },
  });
}
