import { NavLink, Outlet, useLocation, Link } from 'react-router';
import {
  CalendarDays,
  ChartNoAxesColumnIncreasing,
  Clock3,
  UserRound,
  WifiOff,
} from 'lucide-react';
import { useOnline, useSession, UserContext } from '@cp-time/shared/session';
import { Button, EmptyState, ThemeControl } from '@cp-time/ui';
import { Brand, Loading, QueryError } from '../components/common';
import { lazy, Suspense } from 'react';
const Login = lazy(() =>
  import('../features/auth/login').then((module) => ({ default: module.Login })),
);

const navigation = [
  { to: '/', label: 'Сегодня', Icon: Clock3 },
  { to: '/timesheet', label: 'Табель', Icon: CalendarDays },
  { to: '/statistics', label: 'Статистика', Icon: ChartNoAxesColumnIncreasing },
  { to: '/profile', label: 'Профиль', Icon: UserRound },
];
export function Shell() {
  const session = useSession();
  const online = useOnline();
  const location = useLocation();
  if (session.isPending)
    return (
      <main className="session-loading">
        <Loading />
      </main>
    );
  if (session.error)
    return (
      <main className="session-loading">
        <Brand />
        <QueryError error={session.error} retry={() => void session.refetch()} />
      </main>
    );
  if (!session.data)
    return (
      <Suspense
        fallback={
          <main className="session-loading">
            <Loading />
          </main>
        }
      >
        <Login />
      </Suspense>
    );
  const form = location.pathname.startsWith('/entries/');
  return (
    <UserContext.Provider value={session.data}>
      <div className={`employee-shell${form ? ' form-shell' : ''}`}>
        <a className="skip-link" href="#main">
          К содержимому
        </a>
        <header className="employee-header">
          <Brand />
          <ThemeControl compact />
        </header>
        {!online && (
          <div className="offline-notice" role="status">
            <WifiOff size={18} />
            <span>
              Нет подключения. Данные могут быть устаревшими. Сохранение доступно после
              восстановления связи.
            </span>
          </div>
        )}
        <main id="main" className="employee-main" tabIndex={-1}>
          {session.data.employee_id === null && location.pathname !== '/profile' ? (
            <EmptyState
              title="Профиль сотрудника не привязан"
              description="Администратор должен связать вашу учётную запись с карточкой сотрудника."
              action={
                <Button asChild>
                  <Link to="/profile">Открыть профиль</Link>
                </Button>
              }
            />
          ) : (
            <Outlet key={session.data.id} />
          )}
        </main>
        {!form && (
          <nav className="bottom-nav" aria-label="Основная навигация">
            {navigation.map(({ to, label, Icon }) => (
              <NavLink
                key={to}
                to={to}
                end
                className={({ isActive }) => (isActive ? 'active' : '')}
              >
                <Icon size={22} />
                <span>{label}</span>
              </NavLink>
            ))}
          </nav>
        )}
      </div>
    </UserContext.Provider>
  );
}
