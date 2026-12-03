'use client';
import {
  createContext,
  useContext,
  useEffect,
  useState,
  useSyncExternalStore,
  type ReactNode,
} from 'react';
import { QueryClient, QueryClientProvider, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, clearSessionToken, currentUser, type User } from '@cp-time/api-client';
export const sessionKey = ['session'] as const;
export async function replaceSession(client: QueryClient, user: User | null) {
  await client.cancelQueries();
  client.removeQueries({ predicate: (query) => query.queryKey[0] !== 'session' });
  client.getMutationCache().clear();
  // Keep the mounted session observer connected while discarding all private data.
  client.setQueryData(sessionKey, user);
}
export function SessionProvider({ children }: { children: ReactNode }) {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 30_000,
            retry: (count, error) =>
              !(error instanceof ApiError && error.status < 500) && count < 1,
            refetchOnWindowFocus: true,
          },
          mutations: { retry: false },
        },
      }),
  );
  return (
    <QueryClientProvider client={client}>
      <SessionEvents />
      {children}
    </QueryClientProvider>
  );
}
const subscribeOnline = (listener: () => void) => {
  window.addEventListener('online', listener);
  window.addEventListener('offline', listener);
  return () => {
    window.removeEventListener('online', listener);
    window.removeEventListener('offline', listener);
  };
};
export function useOnline() {
  return useSyncExternalStore(
    subscribeOnline,
    () => navigator.onLine,
    () => true,
  );
}
function SessionEvents() {
  const client = useQueryClient();
  useEffect(() => {
    const expired = () => {
      clearSessionToken();
      void replaceSession(client, null);
    };
    window.addEventListener('cp-time:session-expired', expired);
    const channel =
      typeof BroadcastChannel !== 'undefined' ? new BroadcastChannel('cp-time-session') : null;
    if (channel)
      channel.onmessage = (event) => {
        if (event.data === 'logout') expired();
        if (event.data === 'login') {
          clearSessionToken();
          void replaceSession(client, null).then(() =>
            client.invalidateQueries({ queryKey: sessionKey }),
          );
        }
      };
    return () => {
      window.removeEventListener('cp-time:session-expired', expired);
      channel?.close();
    };
  }, [client]);
  return null;
}
export function useSession() {
  const client = useQueryClient();
  return useQuery({
    queryKey: sessionKey,
    queryFn: async ({ signal }) => {
      try {
        return await currentUser(signal);
      } catch (error) {
        if (error instanceof ApiError && error.code === 'not_authenticated') {
          clearSessionToken();
          // Keep this session request alive; cancel and discard all private resource queries.
          const privateQueries = {
            predicate: (query: { queryKey: readonly unknown[] }) => query.queryKey[0] !== 'session',
          };
          await client.cancelQueries(privateQueries);
          client.removeQueries(privateQueries);
          return null;
        }
        throw error;
      }
    },
    staleTime: 0,
    refetchInterval: 60_000,
  });
}
export const UserContext = createContext<User | null>(null);
export function useUser() {
  const user = useContext(UserContext);
  if (!user) throw new Error('Session boundary is required');
  return user;
}
