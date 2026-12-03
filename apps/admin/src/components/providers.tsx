'use client';
import type { ReactNode } from 'react';
import { SessionProvider, useOnline } from '@cp-time/shared/session';
import { Toaster } from '@cp-time/ui';
export { useSession, sessionKey, UserContext, useUser } from '@cp-time/shared/session';
export function Providers({ children }: { children: ReactNode }) {
  return (
    <SessionProvider>
      <OfflineStatus />
      {children}
      <Toaster />
    </SessionProvider>
  );
}
function OfflineStatus() {
  const online = useOnline();
  return online ? null : (
    <div className="offline-banner" role="alert">
      Нет связи с сервером. Проверьте подключение. Данные обновятся после восстановления связи.
    </div>
  );
}
