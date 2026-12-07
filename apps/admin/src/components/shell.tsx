'use client';
import { replaceSession } from '@cp-time/shared/session';
import { useEffect, useState, type ReactNode } from 'react';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { useQueryClient } from '@tanstack/react-query';
import { logout } from '@cp-time/api-client';
import {
  Avatar,
  Button,
  IconButton,
  ThemeControl,
  Drawer,
  Dialog,
  CommandPalette,
  Skeleton,
  EmptyState,
  toast,
} from '@cp-time/ui';
import {
  LayoutDashboard,
  Users,
  CalendarDays,
  FileClock,
  ClipboardCheck,
  Table2,
  ChartNoAxesCombined,
  PanelLeftClose,
  PanelLeftOpen,
  Menu,
  Search,
  LogOut,
  CircleHelp,
  ShieldCheck,
  Calculator,
  Clock,
} from 'lucide-react';
import { Brand } from './brand';
import { useSession, UserContext } from './providers';
import { QueryError } from './api-error';
const allLinks = [
  { href: '/', label: 'Обзор', Icon: LayoutDashboard, group: 'Рабочее пространство' },
  {
    href: '/timesheets',
    label: 'Табели сотрудников',
    Icon: FileClock,
    group: 'Рабочее пространство',
  },
  {
    href: '/approvals',
    label: 'Согласования',
    Icon: ClipboardCheck,
    group: 'Рабочее пространство',
  },
  { href: '/catalogs', label: 'Справочники', Icon: Table2, group: 'Управление' },
  { href: '/employees', label: 'Сотрудники', Icon: Users, group: 'Управление' },
  { href: '/users', label: 'Пользователи и доступ', Icon: ShieldCheck, group: 'Управление' },
  { href: '/calculation-rules', label: 'Расчётные правила', Icon: Calculator, group: 'Управление' },
  { href: '/time-entries', label: 'Записи времени', Icon: Clock, group: 'Управление' },
  { href: '/periods', label: 'Отчётные периоды', Icon: CalendarDays, group: 'Управление' },
  { href: '/reports/monthly', label: 'Месячный отчёт', Icon: Table2, group: 'Отчётность' },
  {
    href: '/reports/summary',
    label: 'Свод за период',
    Icon: ChartNoAxesCombined,
    group: 'Отчётность',
  },
];
const roleNames = {
  ADMIN: 'Администратор',
  ACCOUNTANT: 'Бухгалтер',
  MANAGER: 'Руководитель',
  EMPLOYEE: 'Сотрудник',
} as const;
export function Shell({ children }: { children: ReactNode }) {
  const session = useSession();
  const user = session.data;
  const router = useRouter();
  const pathname = usePathname();
  const queryClient = useQueryClient();
  const [collapsed, setCollapsed] = useState(false);
  const [mobile, setMobile] = useState(false);
  const [command, setCommand] = useState(false);
  const [help, setHelp] = useState(false);
  const [leaving, setLeaving] = useState(false);
  useEffect(() => {
    if (session.isSuccess && !user) router.replace('/login');
  }, [session.isSuccess, user, router]);
  useEffect(() => {
    const listener = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        setCommand((open) => !open);
      }
    };
    window.addEventListener('keydown', listener);
    return () => window.removeEventListener('keydown', listener);
  }, []);
  const leave = async () => {
    setLeaving(true);
    try {
      await logout();
      await replaceSession(queryClient, null);
      router.replace('/login');
    } catch (error) {
      toast.error(error instanceof Error ? error.message : 'Не удалось выйти');
    } finally {
      setLeaving(false);
    }
  };
  if (session.error)
    return (
      <main className="session-state">
        <QueryError
          error={session.error}
          retry={() => {
            void session.refetch();
          }}
        />
      </main>
    );
  if (!user)
    return (
      <main className="session-state" aria-label="Загрузка рабочего пространства" role="status">
        <Skeleton />
        <Skeleton />
        <Skeleton />
      </main>
    );
  if (!user.roles.some((role) => ['ADMIN', 'MANAGER', 'ACCOUNTANT'].includes(role)))
    return (
      <main className="session-state">
        <div className="page-heading">
          <Brand />
          <ThemeControl compact />
        </div>
        <EmptyState
          title="Доступ к управлению ограничен"
          description="Это рабочее пространство для руководителей, бухгалтерии и администраторов. Для доступа обратитесь к администратору организации."
          action={
            <div className="stack">
              <Button asChild>
                {/* eslint-disable-next-line @next/next/no-html-link-for-pages -- Separate PWA outside the Next.js /management basePath. */}
                <a href="/">Открыть личное приложение</a>
              </Button>
              <Button
                variant="secondary"
                loading={leaving}
                onClick={() => {
                  void leave();
                }}
              >
                Выйти из аккаунта
              </Button>
            </div>
          }
        />
      </main>
    );
  const name = [user.first_name, user.last_name].filter(Boolean).join(' ') || user.username;
  const links = allLinks.filter(
    (item) =>
      (item.href !== '/users' || user.roles.includes('ADMIN')) &&
      (item.href !== '/approvals' ||
        user.roles.some((role) => role === 'MANAGER' || role === 'ADMIN')),
  );
  const navigation = (compact: boolean) => (
    <nav aria-label="Основная навигация">
      {links.map((item, index) => (
        <div key={item.href}>
          {(index === 0 || links[index - 1]?.group !== item.group) && (
            <div className="nav-group">
              {compact ? <span aria-hidden="true">·</span> : item.group}
            </div>
          )}
          <Link
            href={item.href}
            className={`nav-link ${pathname === item.href ? 'active' : ''}`}
            aria-current={pathname === item.href ? 'page' : undefined}
            title={compact ? item.label : undefined}
            onClick={() => setMobile(false)}
          >
            <item.Icon size={18} />
            <span className={compact ? 'ui-sr-only' : ''}>{item.label}</span>
          </Link>
        </div>
      ))}
    </nav>
  );
  return (
    <UserContext value={user}>
      <div className={`app-shell ${collapsed ? 'is-collapsed' : ''}`}>
        <a href="#main-content" className="skip-link">
          Перейти к содержимому
        </a>
        <aside className="sidebar">
          <Link href="/" aria-label="CP Time — обзор">
            <Brand compact={collapsed} />
          </Link>
          {navigation(collapsed)}
          <div className="sidebar-bottom">
            <Button variant="ghost" aria-label="Помощь" onClick={() => setHelp(true)}>
              <CircleHelp size={18} />
              {!collapsed && 'Помощь'}
            </Button>
            <div className="sidebar-profile">
              <Avatar name={name} />
              {!collapsed && (
                <div>
                  <strong>{name}</strong>
                  <small>{user.roles.map((role) => roleNames[role]).join(', ')}</small>
                </div>
              )}
            </div>
          </div>
        </aside>
        <div className="workspace">
          <header className="topbar">
            <div className="topbar-left">
              <IconButton
                className="desktop-only"
                label={collapsed ? 'Развернуть меню' : 'Свернуть меню'}
                onClick={() => setCollapsed(!collapsed)}
              >
                {collapsed ? <PanelLeftOpen size={18} /> : <PanelLeftClose size={18} />}
              </IconButton>
              <IconButton
                className="mobile-only"
                label="Открыть меню"
                onClick={() => setMobile(true)}
              >
                <Menu size={20} />
              </IconButton>
              <span>Рабочее пространство</span>
            </div>
            <div className="topbar-actions">
              <ThemeControl compact />
              <Button variant="ghost" aria-label="Быстрый переход" onClick={() => setCommand(true)}>
                <Search size={17} />
                <span className="desktop-only">Найти раздел</span>
                <kbd className="desktop-only">⌘ K</kbd>
              </Button>
              <IconButton
                label="Выйти из аккаунта"
                loading={leaving}
                onClick={() => {
                  void leave();
                }}
              >
                <LogOut size={18} />
              </IconButton>
            </div>
          </header>
          <main id="main-content" className="page-content" tabIndex={-1}>
            {children}
          </main>
          <footer className="workspace-footer">
            CP Time<span>Цифровое Приморье</span>
          </footer>
        </div>
        <Drawer title="Навигация" open={mobile} onOpenChange={setMobile}>
          <Brand />
          {navigation(false)}
          <div className="mobile-nav-footer">
            <ThemeControl />
            <Button
              variant="ghost"
              onClick={() => {
                setMobile(false);
                setHelp(true);
              }}
            >
              Помощь
            </Button>
          </div>
        </Drawer>
        <CommandPalette
          open={command}
          onOpenChange={setCommand}
          items={links.map((item) => ({
            label: item.label,
            onSelect: () => router.push(item.href),
          }))}
        />
        <Dialog title="Помощь" description="Работа в CP Time" open={help} onOpenChange={setHelp}>
          <div className="stack">
            <p>В списках отображаются данные, доступные вашей роли и области ответственности.</p>
            <p>
              При ошибке скопируйте код обращения и передайте администратору вместе с описанием
              действия.
            </p>
            <p>Для быстрого перехода между разделами нажмите Ctrl K или ⌘ K.</p>
          </div>
        </Dialog>
      </div>
    </UserContext>
  );
}
