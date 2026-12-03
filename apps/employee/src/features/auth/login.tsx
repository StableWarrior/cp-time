import { useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { useQueryClient } from '@tanstack/react-query';
import { login } from '@cp-time/api-client';
import { replaceSession } from '@cp-time/shared/session';
import { Button, Field, Input, ThemeControl } from '@cp-time/ui';
import { ArrowRight, Clock3 } from 'lucide-react';
import { Brand, QueryError } from '../../components/common';

const schema = z.object({
  username: z.string().trim().min(1, 'Введите логин').max(150),
  password: z.string().min(1, 'Введите пароль').max(1024),
});
export function Login() {
  const client = useQueryClient();
  const [error, setError] = useState<unknown>(null);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<z.infer<typeof schema>>({
    resolver: zodResolver(schema),
    defaultValues: { username: '', password: '' },
  });
  return (
    <div className="employee-login">
      <header>
        <Brand />
        <ThemeControl compact />
      </header>
      <main>
        <div className="login-welcome">
          <span className="welcome-icon">
            <Clock3 size={26} />
          </span>
          <p className="eyebrow">CP TIME · СОТРУДНИК</p>
          <h1>
            Каждый рабочий день
            <br />
            <span>на своём месте.</span>
          </h1>
          <p className="muted">
            Записывайте время, проверяйте табель
            <br />и отправляйте его на согласование.
          </p>
        </div>
        <section className="card login-card" aria-labelledby="login-title">
          <h2 id="login-title">Вход в CP Time</h2>
          <p className="muted">Ваша рабочая учётная запись</p>
          <form
            className="stack"
            noValidate
            onSubmit={handleSubmit(async (values) => {
              setError(null);
              try {
                const user = await login(values);
                await replaceSession(client, user);
              } catch (cause) {
                setError(cause);
              }
            })}
          >
            <Field
              label="Логин"
              htmlFor="username"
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
              label="Пароль"
              htmlFor="password"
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
            {error !== null && <QueryError error={error} />}
            <Button type="submit" loading={isSubmitting}>
              Войти
              <ArrowRight size={18} />
            </Button>
          </form>
          <p className="login-help">
            Забыли пароль или ещё нет доступа?
            <br />
            Обратитесь к администратору организации.
          </p>
        </section>
      </main>
      <footer>ООО «Цифровое Приморье»</footer>
    </div>
  );
}
