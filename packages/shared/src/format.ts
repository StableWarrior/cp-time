/** Formatting only: all actual/weighted totals and percentages come from the API. */
export function label(labels: unknown, key: string, fallback = 'Без распределения') {
  if (labels && typeof labels === 'object' && key in labels) {
    const value = Reflect.get(labels, key);
    if (typeof value === 'string' && value) return value;
  }
  return fallback;
}
export function duration(minutes: number) {
  return `${Math.floor(minutes / 60)} ч${minutes % 60 ? ` ${minutes % 60} мин` : ''}`;
}
export function decimal(value: string) {
  return value
    .replace(/(\.\d*?)0+$/, '$1')
    .replace(/\.$/, '')
    .replace('.', ',');
}
