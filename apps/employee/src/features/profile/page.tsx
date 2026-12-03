import { useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { logout } from '@cp-time/api-client';
import { replaceSession, useUser } from '@cp-time/shared/session';
import { Avatar, Button, Dialog, ThemeChoice } from '@cp-time/ui';
import { Download, ExternalLink, LogOut, Palette } from 'lucide-react';
import { PageHeading, QueryError } from '../../components/common';
import { useEmployee } from '../../lib/data';

type InstallEvent = Event & {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: string }>;
};
const roleLabels = {
  EMPLOYEE: 'Сотрудник',
  MANAGER: 'Руководитель',
  ACCOUNTANT: 'Бухгалтер',
  ADMIN: 'Администратор',
};
export function Component() {
  const user = useUser();
  const employee = useEmployee();
  const client = useQueryClient();
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [install, setInstall] = useState<InstallEvent | null>(null);
  const [installed, setInstalled] = useState(
    () => matchMedia('(display-mode: standalone)').matches,
  );
  useEffect(() => {
    const capture = (event: Event) => {
      event.preventDefault();
      setInstall(event as InstallEvent);
    };
    const done = () => {
      setInstall(null);
      setInstalled(true);
    };
    window.addEventListener('beforeinstallprompt', capture);
    window.addEventListener('appinstalled', done);
    return () => {
      window.removeEventListener('beforeinstallprompt', capture);
      window.removeEventListener('appinstalled', done);
    };
  }, []);
  const name = employee.data?.full_name || user.username;
  return (
    <div className="stack-lg">
      <PageHeading title="Профиль" subtitle="Учётная запись и настройки приложения" />
      <section className="card stack">
        <div className="profile-person">
          <Avatar name={name} />
          <div>
            <h2>{name}</h2>
            <p className="muted">{user.roles.map((role) => roleLabels[role]).join(' · ')}</p>
          </div>
        </div>
        {employee.data && (
          <dl className="profile-details">
            <dt>Табельный номер</dt>
            <dd>{employee.data.personnel_number}</dd>
            <dt>Подразделение</dt>
            <dd>{employee.data.assignment?.department_name || 'Не назначено'}</dd>
            <dt>Должность</dt>
            <dd>{employee.data.assignment?.position_name || 'Не назначена'}</dd>
          </dl>
        )}
        {employee.error && (
          <QueryError error={employee.error} retry={() => void employee.refetch()} />
        )}
        <p className="muted">Изменить личные данные поможет администратор.</p>
      </section>
      <section className="card stack">
        <h2 className="icon-title">
          <Palette size={20} />
          Тема оформления
        </h2>
        <p className="muted">
          Настройка сохраняется в этом браузере и действует в обоих приложениях CP Time.
        </p>
        <ThemeChoice />
      </section>
      <section className="card stack">
        <h2 className="icon-title">
          <Download size={20} />
          Приложение на устройстве
        </h2>
        {installed ? (
          <p className="muted">CP Time запущен как приложение.</p>
        ) : install ? (
          <Button
            variant="secondary"
            onClick={async () => {
              await install.prompt();
              await install.userChoice;
              setInstall(null);
            }}
          >
            Установить CP Time
          </Button>
        ) : (
          <p className="muted">
            Откройте меню браузера и выберите «Установить приложение» или «Добавить на экран Домой»,
            если эта функция доступна.
          </p>
        )}
        <p className="muted">
          Для просмотра и сохранения рабочего времени нужно подключение к серверу.
        </p>
      </section>
      {user.roles.some((role) => role !== 'EMPLOYEE') && (
        <Button asChild variant="secondary">
          <a href="/management">
            Рабочее пространство
            <ExternalLink size={16} />
          </a>
        </Button>
      )}
      <Button variant="secondary" onClick={() => setConfirm(true)}>
        <LogOut size={18} />
        Выйти из аккаунта
      </Button>
      <Dialog
        title="Выйти из CP Time?"
        description="Для следующего входа понадобятся логин и пароль."
        open={confirm}
        onOpenChange={(value) => {
          if (!busy) setConfirm(value);
        }}
        footer={
          <>
            <Button variant="secondary" disabled={busy} onClick={() => setConfirm(false)}>
              Отмена
            </Button>
            <Button
              loading={busy}
              onClick={async () => {
                setBusy(true);
                setError(null);
                try {
                  await logout();
                  await replaceSession(client, null);
                } catch (cause) {
                  setError(cause);
                } finally {
                  setBusy(false);
                }
              }}
            >
              Выйти
            </Button>
          </>
        }
      >
        {error !== null && <QueryError error={error} />}
      </Dialog>
    </div>
  );
}
