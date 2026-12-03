import { useState } from 'react';
import { businessDate, dateLabel, addDays } from '@cp-time/shared/dates';
import { Button, DatePicker } from '@cp-time/ui';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import { PageHeading } from '../../components/common';
import { DayWork } from './day-work';

export function Component() {
  const today = businessDate();
  const [date, setDate] = useState(today);
  return (
    <div className="stack-lg">
      <PageHeading
        title={date === today ? 'Сегодня' : dateLabel(date)}
        subtitle="Рабочий день складывается из ваших записей"
      />
      <div className="day-navigation">
        <Button
          variant="secondary"
          aria-label="Предыдущий день"
          onClick={() => setDate(addDays(date, -1))}
        >
          <ChevronLeft size={20} />
        </Button>
        <DatePicker
          aria-label="Дата рабочего дня"
          value={date}
          max={today}
          onChange={(event) => {
            if (event.target.value) setDate(event.target.value);
          }}
        />
        <Button
          variant="secondary"
          aria-label="Следующий день"
          disabled={date >= today}
          onClick={() => setDate(addDays(date, 1))}
        >
          <ChevronRight size={20} />
        </Button>
      </div>
      <DayWork key={date} date={date} />
    </div>
  );
}
