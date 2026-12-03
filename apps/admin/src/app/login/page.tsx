'use client';
import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { useQueryClient } from '@tanstack/react-query';
import { login } from '@cp-time/api-client';
import { Button, Field, Input, ThemeControl } from '@cp-time/ui';
import { ArrowRight, ShieldCheck } from 'lucide-react';
import { Brand } from '../../components/brand';
import { useSession } from '../../components/providers';
import { replaceSession } from '@cp-time/shared/session';
import { QueryError } from '../../components/api-error';
const schema = z.object({
  username: z.string().trim().min(1, 'Введите логин').max(150),
  password: z.string().min(1, 'Введите пароль').max(1024),
});
type Values = z.infer<typeof schema>;
export default function LoginPage() {
  const router = useRouter();
  const client = useQueryClient();
  const session = useSession();
  const [error, setError] = useState<Error | null>(null);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { username: '', password: '' },
  });
  useEffect(() => {
    if (session.data) router.replace('/');
  }, [session.data, router]);
  const submit = handleSubmit(async (values) => {
    setError(null);
    try {
      const user = await login(values);
      await replaceSession(client, user);
      router.replace('/');
    } catch (cause) {
      setError(cause instanceof Error ? cause : new Error('Не удалось войти.'));
    }
  });
  return (
    <div className="login-page">
      <header>
        <Brand />
        <ThemeControl compact />
      </header>
      <main className="login-main">
        <div className="login-intro">
          <span className="eyebrow">РАБОЧЕЕ ПРОСТРАНСТВО</span>
          <h1>
            Время под контролем.
            <br />
            <span>Работа в фокусе.</span>
          </h1>
          <p>
            Учёт трудозатрат, согласование табелей
            <br className="desktop-only" /> и отчётные периоды в одном месте.
          </p>
          <div className="login-note">
            <ShieldCheck size={18} />
            <span>Корпоративный доступ</span>
          </div>
        </div>
        <section className="login-card" aria-labelledby="login-title">
          <h2 id="login-title">Вход в CP Time</h2>
          <p>Используйте вашу рабочую учётную запись.</p>
          <form onSubmit={submit} noValidate>
            <Field
              htmlFor="username"
              label="Логин"
              {...(errors.username?.message ? { error: errors.username.message } : {})}
            >
              <Input
                id="username"
                autoComplete="username"
                autoCapitalize="none"
                spellCheck={false}
                aria-invalid={!!errors.username}
                aria-describedby={errors.username ? 'username-error' : undefined}
                {...register('username')}
              />
            </Field>
            <Field
              htmlFor="password"
              label="Пароль"
              {...(errors.password?.message ? { error: errors.password.message } : {})}
            >
              <Input
                id="password"
                type="password"
                autoComplete="current-password"
                aria-invalid={!!errors.password}
                aria-describedby={errors.password ? 'password-error' : undefined}
                {...register('password')}
              />
            </Field>
            {error && (
              <QueryError
                error={error}
                retry={() => {
                  void submit();
                }}
              />
            )}
            <Button type="submit" size="large" loading={isSubmitting}>
              Войти
              <ArrowRight size={16} />
            </Button>
          </form>
          <p className="login-help">
            Нет доступа или забыли пароль?
            <br />
            Обратитесь к администратору вашей организации.
          </p>
        </section>
      </main>
      <footer>
        ООО «Цифровое Приморье»<span>Учёт рабочего времени</span>
      </footer>
    </div>
  );
}
