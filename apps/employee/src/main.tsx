import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { createBrowserRouter, RouterProvider, Link } from 'react-router';
import { SessionProvider } from '@cp-time/shared/session';
import { Button, ErrorState, Toaster } from '@cp-time/ui';
import { Shell } from './app/shell';
import { Loading } from './components/common';
import './app/styles.css';

const router = createBrowserRouter([
  {
    element: <Shell />,
    hydrateFallbackElement: (
      <main className="session-loading">
        <Loading />
      </main>
    ),
    errorElement: (
      <main className="session-loading">
        <ErrorState
          title="Не удалось открыть страницу"
          description="Обновите приложение и повторите попытку."
          onRetry={() => location.reload()}
        />
      </main>
    ),
    children: [
      { index: true, lazy: () => import('./features/today/page') },
      { path: 'timesheet', lazy: () => import('./features/timesheet/page') },
      { path: 'statistics', lazy: () => import('./features/statistics/page') },
      { path: 'profile', lazy: () => import('./features/profile/page') },
      { path: 'entries/new', lazy: () => import('./features/time-entry/page') },
      { path: 'entries/:id/edit', lazy: () => import('./features/time-entry/page') },
      {
        path: '*',
        element: (
          <div className="card stack">
            <h1>Страница не найдена</h1>
            <Button asChild>
              <Link to="/">На сегодня</Link>
            </Button>
          </div>
        ),
      },
    ],
  },
]);
createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <SessionProvider>
      <RouterProvider router={router} />
      <Toaster />
    </SessionProvider>
  </StrictMode>,
);
if (import.meta.env.PROD && 'serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    void navigator.serviceWorker.register('/sw.js').catch(() => {
      /* The online app remains usable when installation is unavailable. */
    });
  });
}
