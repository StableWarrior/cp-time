import { test, expect, type Page, type BrowserContext } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import { mkdir } from 'node:fs/promises';
const password = 'CpTime-browser-test-only-7!passphrase';
const sizes = [
  { width: 1280, height: 720 },
  { width: 1440, height: 900 },
  { width: 1920, height: 1080 },
  { width: 360, height: 800 },
  { width: 390, height: 844 },
  { width: 430, height: 932 },
];
async function noOverflow(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true,
  );
}
async function signIn(page: Page, role = 'admin') {
  await page.goto('/management/login');
  await page.getByLabel('Логин', { exact: true }).fill(`e2e_${role}`);
  await page.getByLabel('Пароль', { exact: true }).fill(password);
  await page.getByRole('button', { name: 'Войти', exact: true }).click();
}
async function authState(page: Page, role: string) {
  const csrf = await page.request.get('/api/v1/auth/csrf/');
  expect(csrf.ok()).toBe(true);
  const response = await page.request.post('/api/v1/auth/login/', {
    headers: { 'X-CSRFToken': (await csrf.json()).csrf_token, Origin: 'http://127.0.0.1:3000' },
    data: { username: `e2e_${role}`, password },
  });
  expect(response.ok()).toBe(true);
}
test('вход, реальные списки, поиск, пагинация, история, выход', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  page.on('console', (message) => {
    if (
      message.type() === 'error' &&
      !(message.location().url.includes('/api/v1/auth/me/') && message.text().includes('403'))
    )
      errors.push(message.text());
  });
  await page.goto('/management/login');
  await page.getByRole('button', { name: 'Войти', exact: true }).click();
  await expect(page.getByText('Введите логин', { exact: true })).toBeVisible();
  await signIn(page);
  await expect(page.getByRole('heading', { name: 'Обзор', exact: true })).toBeVisible();
  await expect(page.getByText('25', { exact: true }).first()).toBeVisible();
  await page.goto('/management/approvals');
  await page.getByLabel('Отчётный месяц').fill('2026-11');
  await page.getByRole('combobox', { name: 'Область очереди' }).click();
  await page.getByRole('option', { name: 'Вся моя область' }).click();
  await page.getByLabel('Сотрудник', { exact: true }).fill('E2E-002');
  await expect(page.getByRole('checkbox', { name: 'Выбрать табель E2E-002' })).toBeDisabled();
  await page.getByRole('button', { name: /Сотрудник02/ }).click();
  await expect(
    page.getByText('Решение может принять только назначенный согласующий.'),
  ).toBeVisible();
  await expect(page.getByRole('button', { name: 'Согласовать', exact: true })).toHaveCount(0);
  await page.keyboard.press('Escape');
  await page
    .getByRole('navigation', { name: 'Основная навигация' })
    .getByRole('link', { name: 'Сотрудники', exact: true })
    .click();
  await expect(page.getByText('1–20 из 25')).toBeVisible();
  await page.getByRole('button', { name: 'Следующая страница' }).click();
  await expect(page.getByText('21–25 из 25')).toBeVisible();
  await page.getByLabel('Поиск сотрудников').fill('E2E-000');
  await expect(page.getByText('1–1 из 1')).toBeVisible();
  await page.getByRole('button', { name: /Демонстрационный-Длинноеимядляпроверки/ }).click();
  await expect(page.getByRole('dialog', { name: 'Карточка сотрудника' })).toBeVisible();
  await page.keyboard.press('Escape');
  await page.getByLabel('Поиск сотрудников').fill('неттакогосотрудника');
  await expect(page.getByRole('heading', { name: 'Сотрудники не найдены' })).toBeVisible();
  await page
    .getByRole('navigation', { name: 'Основная навигация' })
    .getByRole('link', { name: 'Табели сотрудников' })
    .click();
  await page
    .getByRole('button', { name: /Сотрудник/ })
    .first()
    .click();
  await expect(page.getByRole('heading', { name: 'Переходов пока нет' })).toBeVisible();
  await page.keyboard.press('Escape');
  await page.getByRole('button', { name: 'Выйти из аккаунта' }).click();
  await expect(page.getByRole('heading', { name: 'Вход в CP Time' })).toBeVisible();
  await page.goto('/management/employees');
  await expect(page).toHaveURL(/\/login$/);
  expect(errors).toEqual([]);
});
test('границы ролей и серверная область руководителя', async ({ page }) => {
  await signIn(page, 'manager');
  await expect(page.getByRole('heading', { name: 'Обзор', exact: true })).toBeVisible();
  await page.goto('/management/employees');
  await expect(page.getByText('1–20 из 24')).toBeVisible();
  await page.getByLabel('Поиск сотрудников').fill('E2E-024');
  await expect(page.getByRole('heading', { name: 'Сотрудники не найдены' })).toBeVisible();
  await page.getByRole('button', { name: 'Выйти из аккаунта' }).click();
  await expect(page.getByRole('heading', { name: 'Вход в CP Time' })).toBeVisible();
  await signIn(page, 'employee');
  await expect(page.getByRole('heading', { name: 'Доступ к управлению ограничен' })).toBeVisible();
  await expect(page.getByRole('navigation', { name: 'Основная навигация' })).toHaveCount(0);
});
test('ошибка пароля, CSRF и восстановление после потери связи', async ({ page }) => {
  await page.goto('/management/login');
  await page.getByLabel('Логин', { exact: true }).fill('e2e_admin');
  await page.getByLabel('Пароль', { exact: true }).fill('incorrect');
  await page.getByRole('button', { name: 'Войти', exact: true }).click();
  await expect(page.getByText('Неверный логин или пароль.')).toBeVisible();
  const forbidden = await page.request.post('/api/v1/auth/login/', {
    data: { username: 'e2e_admin', password },
  });
  expect(forbidden.status()).toBe(403);
  await authState(page, 'admin');
  await page.goto('/management/employees');
  await expect(page.getByText('1–20 из 25')).toBeVisible();
  await page.context().setOffline(true);
  await page.getByLabel('Поиск сотрудников').fill('нет сети');
  await expect(
    page.getByText(
      'Нет связи с сервером. Проверьте подключение. Данные обновятся после восстановления связи.',
    ),
  ).toBeVisible();
  await page.context().setOffline(false);
  await page.getByLabel('Поиск сотрудников').fill('');
  await expect(page.getByText('1–20 из 25')).toBeVisible();
});
test('UI Kit: выбор значений, длительность, тема и клавиатура', async ({ page }) => {
  await page.goto('/management/ui-kit');
  await page.getByRole('combobox', { name: 'Поиск подразделения' }).click();
  await page.getByRole('combobox', { name: 'Поиск: Поиск подразделения' }).fill('поддержка');
  await page.getByRole('option', { name: 'Техническая поддержка' }).click();
  await expect(page.getByRole('combobox', { name: 'Поиск подразделения' })).toContainText(
    'Техническая поддержка',
  );
  await page.getByRole('button', { name: '8 ч', exact: true }).click();
  await expect(page.getByRole('spinbutton', { name: 'Часы', exact: true })).toHaveValue('8');
  await page.getByRole('button', { name: 'Тема оформления' }).click();
  await page.getByRole('menuitem', { name: 'Тёмная', exact: true }).click();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  await page.reload();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  await page.getByRole('button', { name: 'Bottom sheet', exact: true }).click();
  await expect(page.getByRole('dialog', { name: 'Добавить время' })).toBeVisible();
  await page.keyboard.press('Escape');
  await page.getByRole('button', { name: 'Подтверждение', exact: true }).click();
  await page.getByRole('button', { name: 'Отмена', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Подтверждение', exact: true })).toBeFocused();
  await page.getByRole('button', { name: 'Меню действий', exact: true }).click();
  await page.getByRole('menuitem', { name: 'Показать уведомление' }).click();
  await expect(page.getByText('Действие выполнено', { exact: true })).toBeVisible();
});
test('истёкшая сессия бухгалтера очищает рабочее пространство', async ({ page }) => {
  await page.clock.install();
  await signIn(page, 'accountant');
  await expect(page.getByRole('heading', { name: 'Обзор', exact: true })).toBeVisible();
  await page.goto('/management/approvals');
  await expect(
    page.getByRole('heading', { name: 'Согласования доступны руководителю' }),
  ).toBeVisible();
  await expect(page.getByRole('link', { name: 'Согласования', exact: true })).toHaveCount(0);
  await page.goto('/management');
  await expect(page.getByRole('heading', { name: 'Обзор', exact: true })).toBeVisible();
  await page.goto('/management/employees');
  await expect(page.getByText('1–20 из 25')).toBeVisible();
  await page.context().clearCookies();
  await page.clock.fastForward(61_000);
  await expect(page.getByRole('heading', { name: 'Вход в CP Time' })).toBeVisible();
  await expect(page.getByText('1–20 из 25')).toHaveCount(0);
});
test.describe('визуальная проверка', () => {
  let cookies: Awaited<ReturnType<BrowserContext['cookies']>>;
  test.beforeAll(async ({ browser }) => {
    const context = await browser.newContext({ baseURL: 'http://127.0.0.1:3000' });
    const page = await context.newPage();
    await authState(page, 'admin');
    cookies = await context.cookies();
    await context.close();
  });
  for (const theme of ['light', 'dark'] as const)
    for (const size of sizes) {
      test(`${theme} ${size.width}×${size.height}: UI Kit, диалоги и рабочее пространство`, async ({
        page,
      }) => {
        await mkdir('docs/screenshots', { recursive: true });
        const errors: string[] = [];
        page.on('pageerror', (error) => errors.push(error.message));
        page.on('console', (message) => {
          if (
            message.type() === 'error' &&
            !(message.location().url.includes('/api/v1/auth/me/') && message.text().includes('403'))
          )
            errors.push(message.text());
        });
        await page.setViewportSize(size);
        await page.emulateMedia({ colorScheme: theme, reducedMotion: 'reduce' });
        await page.addInitScript((theme) => localStorage.setItem('cp-time.theme', theme), theme);
        await page.goto('/management/ui-kit');
        await expect(page.getByRole('heading', { name: 'UI Kit', exact: true })).toBeVisible();
        await page.evaluate(() => document.fonts.ready);
        await noOverflow(page);
        expect(
          (await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze())
            .violations,
        ).toEqual([]);
        await page.screenshot({
          path: `docs/screenshots/ui-kit-${theme}-${size.width}.png`,
          fullPage: true,
        });
        const opener = page.getByRole('button', { name: 'Открыть диалог', exact: true });
        await opener.click();
        await expect(page.getByRole('dialog', { name: 'Пример диалога' })).toBeVisible();
        await page.keyboard.press('Tab');
        await page.keyboard.press('Shift+Tab');
        expect(
          await page.evaluate(() => !!document.activeElement?.closest('[role="dialog"]')),
        ).toBe(true);
        await page.keyboard.press('Escape');
        await expect(opener).toBeFocused();
        await page.getByRole('button', { name: 'Открыть drawer', exact: true }).click();
        await expect(page.getByRole('dialog', { name: 'Детали записи' })).toBeVisible();
        await noOverflow(page);
        await page.screenshot({ path: `docs/screenshots/drawer-${theme}-${size.width}.png` });
        await page.keyboard.press('Escape');
        await page.goto('/management/login');
        await page.screenshot({ path: `docs/screenshots/login-${theme}-${size.width}.png` });
        await noOverflow(page);
        await page.context().addCookies(cookies);
        await page.goto('/management');
        await expect(page.getByRole('heading', { name: 'Обзор', exact: true })).toBeVisible();
        await expect(page.getByText('25', { exact: true }).first()).toBeVisible();
        await noOverflow(page);
        expect(
          (await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze())
            .violations,
        ).toEqual([]);
        await page.screenshot({
          path: `docs/screenshots/overview-${theme}-${size.width}.png`,
          fullPage: true,
        });
        if (size.width < 800) {
          await page.getByRole('button', { name: 'Открыть меню' }).click();
          await expect(page.getByRole('dialog', { name: 'Навигация' })).toBeVisible();
          await page
            .getByRole('dialog')
            .getByRole('link', { name: 'Сотрудники', exact: true })
            .click();
        } else {
          await page.getByRole('button', { name: 'Свернуть меню' }).click();
          await page
            .getByRole('navigation', { name: 'Основная навигация' })
            .getByRole('link', { name: 'Сотрудники', exact: true })
            .click();
        }
        await expect(page.getByText('1–20 из 25')).toBeVisible();
        await noOverflow(page);
        await page.screenshot({
          path: `docs/screenshots/employees-${theme}-${size.width}.png`,
          fullPage: true,
        });
        if (size.width < 800)
          expect(
            await page
              .locator('.ui-table-scroll')
              .evaluate((node) => node.scrollWidth > node.clientWidth),
          ).toBe(true);
        expect(errors).toEqual([]);
      });
    }
});
