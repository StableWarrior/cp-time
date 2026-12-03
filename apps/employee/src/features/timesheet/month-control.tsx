import { useSearchParams } from 'react-router';
import { businessDate } from '@cp-time/shared/dates';
import { Button, MonthPicker } from '@cp-time/ui';
import { ChevronLeft, ChevronRight } from 'lucide-react';

export function useSelectedMonth() {
  const [params, setParams] = useSearchParams();
  const requested = params.get('month');
  const month =
    requested && /^\d{4}-(0[1-9]|1[0-2])$/.test(requested) ? requested : businessDate().slice(0, 7);
  return { month: `${month}-01`, params, setParams };
}
export function MonthControl({
  month,
  onChange,
}: {
  month: string;
  onChange: (month: string) => void;
}) {
  const move = (offset: number) => {
    const date = new Date(`${month}T12:00:00Z`);
    date.setUTCMonth(date.getUTCMonth() + offset);
    onChange(date.toISOString().slice(0, 7));
  };
  return (
    <div className="day-navigation">
      <Button variant="secondary" aria-label="Предыдущий месяц" onClick={() => move(-1)}>
        <ChevronLeft size={20} />
      </Button>
      <MonthPicker
        aria-label="Месяц табеля"
        value={month.slice(0, 7)}
        onChange={(event) => {
          if (event.target.value) onChange(event.target.value);
        }}
      />
      <Button variant="secondary" aria-label="Следующий месяц" onClick={() => move(1)}>
        <ChevronRight size={20} />
      </Button>
    </div>
  );
}
