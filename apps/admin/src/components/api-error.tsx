'use client';
import { ApiError } from '@cp-time/api-client';
import { ErrorState } from '@cp-time/ui';
export function QueryError({ error, retry }: { error: Error; retry: () => void }) {
  return (
    <ErrorState
      description={
        error instanceof TypeError
          ? 'Нет связи с сервером. Проверьте интернет и повторите запрос.'
          : error.message
      }
      onRetry={retry}
      {...(error instanceof ApiError && error.correlationId
        ? { correlationId: error.correlationId }
        : {})}
    />
  );
}
