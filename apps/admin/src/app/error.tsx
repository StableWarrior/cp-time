'use client';
import { ErrorState } from '@cp-time/ui';
export default function ErrorPage({ reset }: { reset: () => void }) {
  return (
    <main className="session-state">
      <ErrorState
        title="Не удалось открыть страницу"
        description="Повторите попытку. Если ошибка сохранится, обратитесь к администратору."
        onRetry={reset}
      />
    </main>
  );
}
