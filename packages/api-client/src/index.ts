import { customAlphabet } from 'nanoid';
import createClient from 'openapi-fetch';
import type { paths, components } from './schema';
export type { paths, components } from './schema';
export type User = components['schemas']['User'];
const nanoid = customAlphabet('1234567890abcdef', 32);
export const idempotencyKey = () => nanoid();
export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
    public correlationId?: string,
    public code?: string,
    public fields?: unknown,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}
let csrfToken = '';
export function clearSessionToken() {
  csrfToken = '';
}
async function csrf(): Promise<string> {
  if (!csrfToken) {
    const response = await fetch('/api/v1/auth/csrf/', {
      credentials: 'same-origin',
      cache: 'no-store',
    });
    if (!response.ok)
      throw new ApiError('Не удалось установить защищённое соединение.', response.status);
    const data = (await response.json()) as components['schemas']['CSRF'];
    csrfToken = data.csrf_token;
  }
  return csrfToken;
}
export const api = createClient<paths>({ credentials: 'same-origin', cache: 'no-store' });
api.use({
  async onRequest({ request }) {
    if (!['GET', 'HEAD', 'OPTIONS'].includes(request.method)) {
      request.headers.set('X-CSRFToken', await csrf());
      if (!request.headers.has('Idempotency-Key')) {
        request.headers.set('Idempotency-Key', idempotencyKey());
      }
    }
    return request;
  },
  async onResponse({ response, request }) {
    if (!response.ok) {
      const payload = (await response
        .clone()
        .json()
        .catch(() => null)) as Partial<components['schemas']['Error']> | null;
      const message =
        payload?.message ||
        (response.status === 403
          ? 'Доступ запрещён или сессия истекла.'
          : response.status === 429
            ? 'Слишком много попыток. Подождите и повторите.'
            : 'Не удалось выполнить запрос.');
      if (
        payload?.code === 'not_authenticated' &&
        !request.url.endsWith('/auth/me/') &&
        typeof window !== 'undefined'
      )
        window.dispatchEvent(new Event('cp-time:session-expired'));
      if (payload?.code === 'csrf_failed') clearSessionToken();
      throw new ApiError(
        message,
        response.status,
        payload?.correlation_id || response.headers.get('X-Correlation-ID') || undefined,
        payload?.code,
        payload?.fields,
      );
    }
    return response;
  },
});
export async function currentUser(signal?: AbortSignal) {
  const { data } = await api.GET('/api/v1/auth/me/', { ...(signal ? { signal } : {}) });
  if (!data) throw new Error('Пустой ответ сервера');
  return data;
}
export async function login(credentials: components['schemas']['Login']) {
  const { data } = await api.POST('/api/v1/auth/login/', { body: credentials });
  if (!data) throw new Error('Пустой ответ сервера');
  csrfToken = data.csrf_token;
  announceSession('login');
  return data.user;
}
export async function logout() {
  await api.POST('/api/v1/auth/logout/');
  clearSessionToken();
  announceSession('logout');
}

function announceSession(action: 'login' | 'logout') {
  if (typeof BroadcastChannel !== 'undefined') {
    const channel = new BroadcastChannel('cp-time-session');
    channel.postMessage(action);
    channel.close();
  }
}
