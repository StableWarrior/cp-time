import { useRef, useState } from 'react';
import { businessDate, dateLabel } from '@cp-time/shared/dates';
import { duration, type Preview } from '../../lib/data';

export function MonthCalendar({
  month,
  days,
  onSelect,
}: {
  month: string;
  days: Preview['days'];
  onSelect: (date: string) => void;
}) {
  const root = useRef<HTMLDivElement>(null);
  const today = businessDate();
  const [focus, setFocus] = useState(today.startsWith(month.slice(0, 7)) ? today : month);
  const start = new Date(`${month}T12:00:00Z`);
  const offset = (start.getUTCDay() + 6) % 7;
  const length = new Date(
    Date.UTC(start.getUTCFullYear(), start.getUTCMonth() + 1, 0),
  ).getUTCDate();
  const totals = new Map(days.map((day) => [day.work_date, day.total_minutes]));
  return (
    <div className="month-calendar" ref={root}>
      <div className="calendar-weekdays" aria-hidden="true">
        {['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс'].map((day) => (
          <span key={day}>{day}</span>
        ))}
      </div>
      <div className="calendar-days" role="group" aria-label="Дни месяца">
        {Array.from({ length: offset }, (_, index) => (
          <span key={`empty-${index}`} />
        ))}
        {Array.from({ length }, (_, index) => {
          const day = index + 1;
          const date = `${month.slice(0, 7)}-${String(day).padStart(2, '0')}`;
          const total = totals.get(date) || 0;
          const weekend = (index + offset) % 7 >= 5;
          return (
            <button
              type="button"
              key={date}
              data-date={date}
              className={`calendar-day${weekend ? ' weekend' : ''}${date === today ? ' today' : ''}${total ? ' has-time' : ''}`}
              aria-label={`${dateLabel(date)}: ${duration(total)}${date === today ? ', сегодня' : ''}`}
              aria-current={date === today ? 'date' : undefined}
              tabIndex={focus === date ? 0 : -1}
              onFocus={() => setFocus(date)}
              onClick={() => onSelect(date)}
              onKeyDown={(event) => {
                let next = day;
                switch (event.key) {
                  case 'ArrowLeft':
                    next--;
                    break;
                  case 'ArrowRight':
                    next++;
                    break;
                  case 'ArrowUp':
                    next -= 7;
                    break;
                  case 'ArrowDown':
                    next += 7;
                    break;
                  case 'Home':
                    next -= (day - 1 + offset) % 7;
                    break;
                  case 'End':
                    next += 6 - ((day - 1 + offset) % 7);
                    break;
                  default:
                    return;
                }
                event.preventDefault();
                const target = `${month.slice(0, 7)}-${String(Math.max(1, Math.min(length, next))).padStart(2, '0')}`;
                setFocus(target);
                root.current?.querySelector<HTMLButtonElement>(`[data-date="${target}"]`)?.focus();
              }}
            >
              <span>{day}</span>
              <small>
                {total ? `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')}` : '—'}
              </small>
            </button>
          );
        })}
      </div>
      <p className="calendar-legend">
        Фактическое время · часы:минуты
        <br />
        Нажмите на день, чтобы посмотреть записи.
      </p>
    </div>
  );
}
