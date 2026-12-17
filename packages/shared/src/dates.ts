import { BUSINESS_TIME_ZONE, UI_LOCALE } from './index';
export function businessDate() {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: BUSINESS_TIME_ZONE,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).formatToParts(new Date());
  return ['year', 'month', 'day']
    .map((type) => parts.find((part) => part.type === type)?.value)
    .join('-');
}
export function isWeekend(value: string) {
  if (!value) return false;
  const day = new Date(`${value}T12:00:00Z`).getUTCDay();
  return day === 0 || day === 6;
}
export function addDays(value: string, amount: number) {
  const date = new Date(`${value}T12:00:00Z`);
  date.setUTCDate(date.getUTCDate() + amount);
  return date.toISOString().slice(0, 10);
}
export function monthEnd(month: string) {
  const [year, number] = month.split('-').map(Number);
  return new Date(Date.UTC(year!, number!, 0, 12)).toISOString().slice(0, 10);
}
export function dateLabel(
  value: string,
  options: Intl.DateTimeFormatOptions = { day: 'numeric', month: 'long', weekday: 'long' },
) {
  return new Intl.DateTimeFormat(UI_LOCALE, { ...options, timeZone: 'UTC' }).format(
    new Date(`${value}T12:00:00Z`),
  );
}
export function monthLabel(month: string) {
  return dateLabel(`${month.slice(0, 7)}-01`, { month: 'long', year: 'numeric' });
}
export function isISODate(value: string | null): value is string {
  if (!value || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const parsed = new Date(`${value}T12:00:00Z`);
  return Number.isFinite(parsed.getTime()) && parsed.toISOString().slice(0, 10) === value;
}
