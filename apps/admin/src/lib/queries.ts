'use client';
import { useEffect, useState } from 'react';
import { api } from '@cp-time/api-client';
import { useQuery } from '@tanstack/react-query';
import { useUser } from '../components/providers';
export function useDebounce(value: string) {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setDebounced(value), 300);
    return () => clearTimeout(timer);
  }, [value]);
  return debounced;
}
export function usePeriods(page = 1, month = '') {
  const user = useUser();
  return useQuery({
    queryKey: [user.id, 'periods', page, month],
    queryFn: async ({ signal }) => {
      const { data } = await api.GET('/api/v1/periods/', {
        signal,
        params: { query: { page, page_size: 20, ...(month ? { month: `${month}-01` } : {}) } },
      });
      if (!data) throw new Error('Пустой ответ сервера');
      return data;
    },
  });
}
export function monthLabel(value: string) {
  return new Intl.DateTimeFormat('ru-RU', {
    month: 'long',
    year: 'numeric',
    timeZone: 'UTC',
  }).format(new Date(`${value.slice(0, 7)}-01T00:00:00Z`));
}
export function currentMonth() {
  const parts = new Intl.DateTimeFormat('en-CA', {
    year: 'numeric',
    month: '2-digit',
    timeZone: 'Asia/Vladivostok',
  }).formatToParts(new Date());
  return `${parts.find((part) => part.type === 'year')?.value}-${parts.find((part) => part.type === 'month')?.value}`;
}
