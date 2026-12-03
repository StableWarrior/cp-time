import { Link } from 'react-router';
import { ApiError } from '@cp-time/api-client';
import { Button, ErrorState, Skeleton } from '@cp-time/ui';
import { ArrowLeft, ChevronLeft, ChevronRight } from 'lucide-react';
import { errorText } from '../lib/data';

export function Brand() {
  return (
    <Link to="/" className="employee-brand" aria-label="CP Time — сегодня">
      <span className="brand-mark">CP</span>
      <span>
        CP Time<small>Моё рабочее время</small>
      </span>
    </Link>
  );
}
export function Loading() {
  return (
    <div className="stack" role="status" aria-label="Загрузка данных">
      <Skeleton className="loading-title" />
      <Skeleton className="loading-card" />
      <span className="ui-sr-only">Загрузка данных</span>
    </div>
  );
}
export function QueryError({ error, retry }: { error: unknown; retry?: () => void }) {
  return (
    <ErrorState
      description={errorText(error)}
      {...(retry ? { onRetry: retry } : {})}
      {...(error instanceof ApiError && error.correlationId
        ? { correlationId: error.correlationId }
        : {})}
    />
  );
}
export function PageHeading({ title, subtitle }: { title: string; subtitle?: string }) {
  return (
    <header className="employee-page-heading">
      <p className="eyebrow">МОЁ ВРЕМЯ</p>
      <h1>{title}</h1>
      {subtitle && <p className="muted">{subtitle}</p>}
    </header>
  );
}
export function Back({ to = '/' }: { to?: string }) {
  return (
    <Button variant="ghost" asChild>
      <Link to={to}>
        <ArrowLeft size={18} />
        Назад
      </Link>
    </Button>
  );
}
export function Pagination({
  page,
  count,
  onChange,
}: {
  page: number;
  count: number;
  onChange: (page: number) => void;
}) {
  if (count <= 20) return null;
  return (
    <nav className="pagination" aria-label="Страницы списка">
      <Button
        variant="secondary"
        disabled={page === 1}
        onClick={() => onChange(page - 1)}
        aria-label="Предыдущая страница"
      >
        <ChevronLeft size={18} />
      </Button>
      <span>
        {page} / {Math.ceil(count / 20)}
      </span>
      <Button
        variant="secondary"
        disabled={page * 20 >= count}
        onClick={() => onChange(page + 1)}
        aria-label="Следующая страница"
      >
        <ChevronRight size={18} />
      </Button>
    </nav>
  );
}
