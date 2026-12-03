import { test, expect, type Page, type BrowserContext } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import { mkdir } from 'node:fs/promises';

test.use({ baseURL: 'http://127.0.0.1:5173' });
const password = 'CpTime-browser-test-only-7!passphrase';
let cookies: Awaited<ReturnType<BrowserContext['cookies']>>;
test.beforeAll(async ({ browser }) => {
  const context = await browser.newContext({ baseURL: 'http://127.0.0.1:5173' });
  const page = await context.newPage();
  await page.goto('/');
  await page.getByRole('button', { name: 'Войти', exact: true }).click();
  await expect(page.getByText('Введите логин', { exact: true })).toBeVisible();
  await page.getByLabel('Логин', { exact: true }).fill('e2e_employee');
  await page.getByLabel('Пароль', { exact: true }).fill(password);
  await page.getByRole('button', { name: 'Войти', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Сегодня', exact: true })).toBeVisible();
  cookies = await context.cookies();
  await context.close();
});
test.beforeEach(async ({ context }) => {
  await context.addCookies(cookies);
});
async function choose(page: Page, title: string, name: RegExp) {
  await page.getByRole('button', { name: title, exact: true }).click();
  const dialog = page.getByRole('dialog', { name: title, exact: true });
  await expect(dialog).toBeVisible();
  await dialog.getByRole('button', { name }).click();
  await expect(dialog).not.toBeVisible();
}
async function fillEntry(page: Page, date: string, comment: string) {
  await page.goto(`/entries/new?date=${date}`);
  await expect(page.getByRole('heading', { name: 'Добавить время', exact: true })).toBeVisible();
  await choose(page, 'Сервис / проект', /Портал цифровых/);
  await choose(page, 'Концедент', /Приморский край/);
  await choose(page, 'Вид работ', /Разработка/);
  await choose(page, 'Тариф', /REGULAR/);
  await page.getByRole('button', { name: '2 ч', exact: true }).click();
  await page.getByLabel('Комментарий', { exact: true }).fill(comment);
}
async function mutationHeaders(page: Page) {
  const response = await page.request.get('/api/v1/auth/csrf/');
  expect(response.ok()).toBe(true);
  return {
    'X-CSRFToken': (await response.json()).csrf_token,
    Origin: 'http://127.0.0.1:5173',
    'Idempotency-Key': crypto.randomUUID(),
  };
}
async function entries(page: Page, date: string) {
  const response = await page.request.get(`/api/v1/time-entries/me/?work_date=${date}`);
  expect(response.ok()).toBe(true);
  return await response.json();
}
async function noOverflow(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
}
test('реальные create/edit/delete, конфликт ревизии и сохранность ввода', async ({ page }) => {
  await fillEntry(page, '2026-11-07', 'Первое сохранение через PWA');
  await page.getByRole('button', { name: 'Сохранить время', exact: true }).click();
  await expect(page.getByRole('dialog')).toContainText('Первое сохранение через PWA');
  const row = (await entries(page, '2026-11-07')).results[0];
  expect(row.duration_minutes).toBe(120);
  await page.getByRole('link', { name: 'Изменить', exact: true }).click();
  await expect(page.getByLabel('Комментарий', { exact: true })).toHaveValue(
    'Первое сохранение через PWA',
  );
  const concurrent = await page.request.patch(`/api/v1/time-entries/${row.id}/`, {
    headers: await mutationHeaders(page),
    data: {
      expected_revision: row.revision,
      comment: 'Серверная правка',
      reason: 'Проверка конфликта',
    },
  });
  expect(concurrent.ok()).toBe(true);
  await page.getByLabel('Комментарий', { exact: true }).fill('Мой несохранённый текст');
  await page.getByRole('button', { name: 'Сохранить время', exact: true }).click();
  await expect(page.getByText(/Данные уже изменились/)).toBeVisible();
  await expect(page.getByLabel('Комментарий', { exact: true })).toHaveValue(
    'Мой несохранённый текст',
  );
  await page.getByRole('button', { name: 'Загрузить актуальные данные' }).click();
  await page.getByRole('button', { name: 'Заменить данные' }).click();
  await expect(page.getByLabel('Комментарий', { exact: true })).toHaveValue('Серверная правка');
  await page.getByLabel('Комментарий', { exact: true }).fill('Правка проверена');
  await page.getByRole('button', { name: 'Сохранить время', exact: true }).click();
  await expect(page.getByRole('dialog')).toContainText('Правка проверена');
  await page.getByRole('button', { name: /Удалить запись:/ }).click();
  await page
    .getByRole('dialog', { name: 'Удалить запись?' })
    .getByRole('button', { name: 'Удалить', exact: true })
    .click();
  await expect(page.getByRole('heading', { name: 'Пока нет записей' })).toBeVisible();
  expect((await entries(page, '2026-11-07')).count).toBe(0);
});
test('обрыв ответа после сохранения: повтор с тем же ключом без дубликата', async ({ page }) => {
  await fillEntry(page, '2026-11-08', 'Повтор безопасен');
  const keys: string[] = [];
  let lost = false;
  await page.route('**/api/v1/time-entries/', async (route) => {
    if (route.request().method() !== 'POST') {
      await route.continue();
      return;
    }
    keys.push(route.request().headers()['idempotency-key']!);
    if (!lost) {
      lost = true;
      const response = await route.fetch();
      expect(response.ok()).toBe(true);
      await route.abort('failed');
    } else await route.continue();
  });
  await page.getByRole('button', { name: 'Сохранить время', exact: true }).click();
  await expect(page.getByText(/Ответ не получен. Запись могла сохраниться/)).toBeVisible();
  await expect(page.getByLabel('Комментарий', { exact: true })).toBeDisabled();
  await page.getByRole('button', { name: 'Повторить запрос', exact: true }).click();
  await expect(page.getByRole('dialog')).toContainText('Повтор безопасен');
  expect(keys).toHaveLength(2);
  expect(keys[1]).toBe(keys[0]);
  expect((await entries(page, '2026-11-08')).count).toBe(1);
});
test('копирование дня, серверные итоги и запрет копирования в тот же день', async ({ page }) => {
  await page.goto('/');
  await page.getByLabel('Дата рабочего дня').fill('2026-11-09');
  await page.getByRole('button', { name: 'Скопировать записи другого дня' }).click();
  await page.getByLabel('Из какого дня').fill('2026-11-09');
  await expect(page.getByText('Выберите другой день.')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Скопировать', exact: true })).toBeDisabled();
  await page.getByLabel('Из какого дня').fill('2026-11-05');
  await expect(page.getByText('В выбранном дне: 2 ч.')).toBeVisible();
  await page.getByRole('button', { name: 'Скопировать', exact: true }).click();
  await expect(page.getByRole('dialog', { name: 'Скопировать день' })).not.toBeVisible();
  expect((await entries(page, '2026-11-09')).count).toBe(1);
  await expect(page.getByRole('region', { name: 'Итоги дня' })).toContainText('2 ч');
});
test('валидация, поиск справочника, несохранённый ввод, offline и граница владельца', async ({
  page,
  context,
}) => {
  await page.goto('/entries/new?date=2026-11-10');
  await page.getByRole('button', { name: 'Сохранить время' }).click();
  await expect(page.getByText('Выберите вид работ', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Сервис / проект', exact: true }).click();
  const picker = page.getByRole('dialog', { name: 'Сервис / проект', exact: true });
  await picker.getByRole('button', { name: 'Следующая страница' }).click();
  await expect(picker.getByText('2 / 2')).toBeVisible();
  await picker.getByRole('textbox', { name: 'Поиск: Сервис / проект' }).fill('не существует');
  await expect(picker.getByText(/Ничего не найдено/)).toBeVisible();
  await page.keyboard.press('Escape');
  await page.getByLabel('Комментарий', { exact: true }).fill('Не терять');
  await page.getByRole('link', { name: 'Назад', exact: true }).click();
  await expect(page.getByRole('dialog', { name: 'Выйти без сохранения?' })).toBeVisible();
  await page.getByRole('button', { name: 'Остаться', exact: true }).click();
  await expect(page.getByLabel('Комментарий', { exact: true })).toHaveValue('Не терять');
  await context.setOffline(true);
  await expect(page.getByText(/Нет подключения. Данные могут быть устаревшими/)).toBeVisible();
  await expect(page.getByRole('button', { name: 'Сохранить время' })).toBeDisabled();
  await context.setOffline(false);
  await page.getByRole('link', { name: 'Назад', exact: true }).click();
  await page.getByRole('button', { name: 'Выйти без сохранения', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Сегодня', exact: true })).toBeVisible();
  const own = (await entries(page, '2026-08-05')).results[0];
  const foreign = await page.request.get(`/api/v1/time-entries/${own.id + 1}/`);
  expect(foreign.status()).toBe(404);
  const csrf = await page.request.post('/api/v1/time-entries/', { data: {} });
  expect(csrf.status()).toBe(403);
});
test('возврат, согласованный и закрытый табели, клавиатура календаря', async ({ page }) => {
  for (const [month, status, writable] of [
    ['10', 'Возвращён', true],
    ['09', 'Согласован', false],
    ['08', 'Закрыт', false],
  ] as const) {
    await page.goto(`/timesheet?month=2026-${month}`);
    await expect(page.getByText(status, { exact: true })).toBeVisible();
    if (writable)
      await expect(page.getByText('Проверка интерфейса в изолированной базе')).toBeVisible();
    const first = page.locator('.calendar-day').first();
    await first.focus();
    await page.keyboard.press('ArrowRight');
    await expect(page.locator('.calendar-day').nth(1)).toBeFocused();
    await page.locator(`[data-date="2026-${month}-05"]`).click();
    const day = page.getByRole('dialog');
    await expect(
      day.getByText('Тестовая запись: проверка интерфейса на отдельной базе.'),
    ).toBeVisible();
    await expect(day.getByRole('link', { name: 'Добавить время', exact: true })).toHaveCount(
      writable ? 1 : 0,
    );
    await expect(day.getByRole('link', { name: 'Изменить', exact: true })).toHaveCount(
      writable ? 1 : 0,
    );
    if (!writable) {
      await page.goto(`/entries/${(await entries(page, `2026-${month}-05`)).results[0].id}/edit`);
      await expect(page.getByRole('button', { name: 'Сохранить время' })).toBeDisabled();
    }
  }
});

const sizes = [
  { width: 1280, height: 720 },
  { width: 1440, height: 900 },
  { width: 1920, height: 1080 },
  { width: 360, height: 800 },
  { width: 390, height: 844 },
  { width: 430, height: 932 },
];
for (const theme of ['light', 'dark'] as const)
  for (const size of sizes)
    test(`PWA ${theme} ${size.width}×${size.height}: экраны, доступность и overflow`, async ({
      page,
    }) => {
      test.setTimeout(120_000);
      const errors: string[] = [];
      page.on('pageerror', (error) => errors.push(error.message));
      page.on('console', (message) => {
        if (
          message.type() === 'error' &&
          !(message.location().url.includes('/api/v1/auth/me/') && message.text().includes('403'))
        )
          errors.push(message.text());
      });
      await mkdir('docs/screenshots', { recursive: true });
      await page.setViewportSize(size);
      await page.emulateMedia({ colorScheme: theme, reducedMotion: 'reduce' });
      await page.addInitScript((value) => localStorage.setItem('cp-time.theme', value), theme);
      await page.context().clearCookies();
      await page.goto('/');
      await expect(page.getByRole('heading', { name: 'Вход в CP Time' })).toBeVisible();
      await noOverflow(page);
      expect(
        (await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze())
          .violations,
      ).toEqual([]);
      await page.screenshot({
        path: `docs/screenshots/employee-login-${theme}-${size.width}.png`,
        fullPage: true,
      });
      await page.context().addCookies(cookies);
      for (const [name, url, heading] of [
        ['today', '/', 'Сегодня'],
        ['timesheet', '/timesheet?month=2026-11', 'Мой табель'],
        ['entry', '/entries/new?date=2026-11-12', 'Добавить время'],
        ['statistics', '/statistics?month=2026-11', 'Статистика'],
        ['profile', '/profile', 'Профиль'],
      ] as const) {
        await page.goto(url);
        await expect(page.getByRole('heading', { name: heading, exact: true })).toBeVisible();
        if (name === 'today') await page.getByLabel('Дата рабочего дня').fill('2026-11-05');
        await expect(page.getByRole('status', { name: 'Загрузка данных' })).toHaveCount(0);
        await page.evaluate(() => document.fonts.ready);
        await noOverflow(page);
        expect(
          (await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze())
            .violations,
        ).toEqual([]);
        await page.screenshot({
          path: `docs/screenshots/employee-${name}-${theme}-${size.width}.png`,
          fullPage: true,
        });
        if (name === 'timesheet') {
          await page.locator('[data-date="2026-11-05"]').click();
          await expect(
            page
              .getByRole('dialog')
              .getByText('Тестовая запись: проверка интерфейса на отдельной базе.'),
          ).toBeVisible();
          await noOverflow(page);
          await page.screenshot({
            path: `docs/screenshots/employee-day-sheet-${theme}-${size.width}.png`,
          });
          await page.keyboard.press('Escape');
        }
      }
      expect(errors).toEqual([]);
    });
test('отправка табеля с подтверждением и блокировка дальнейшего редактирования', async ({
  page,
}) => {
  await page.goto('/timesheet?month=2026-11');
  await page.getByRole('button', { name: 'Отправить на согласование', exact: true }).click();
  await page
    .getByRole('dialog', { name: 'Отправить табель?' })
    .getByRole('button', { name: 'Отправить', exact: true })
    .click();
  await expect(page.getByText('На согласовании', { exact: true })).toBeVisible();
  await page.locator('[data-date="2026-11-05"]').click();
  await expect(
    page.getByRole('dialog').getByRole('link', { name: 'Изменить', exact: true }),
  ).toHaveCount(0);
  await page.goto('/entries/new?date=2026-11-05');
  await expect(page.getByRole('button', { name: 'Сохранить время' })).toBeDisabled();
});
test('тема light/dark/system сохраняется и синхронизируется между клиентами', async ({
  page,
  context,
}) => {
  await page.goto('/profile');
  await page.getByRole('radio', { name: 'Тёмная', exact: true }).click();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  await page.reload();
  await expect(page.getByRole('radio', { name: 'Тёмная', exact: true })).toBeChecked();
  const management = await context.newPage();
  await management.goto('/management');
  await expect(management.locator('html')).toHaveAttribute('data-theme', 'dark');
  await page.getByRole('radio', { name: 'Светлая', exact: true }).click();
  await expect(management.locator('html')).toHaveAttribute('data-theme', 'light');
  await page.getByRole('radio', { name: 'Как в системе', exact: true }).click();
  await page.emulateMedia({ colorScheme: 'dark' });
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  await page.emulateMedia({ colorScheme: 'light' });
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
  await management.close();
});
test('выход из PWA сразу очищает второй клиент и сессию', async ({ browser }) => {
  const context = await browser.newContext({ baseURL: 'http://127.0.0.1:5173' });
  const page = await context.newPage();
  const csrf = await page.request.get('/api/v1/auth/csrf/');
  const auth = await page.request.post('/api/v1/auth/login/', {
    headers: { 'X-CSRFToken': (await csrf.json()).csrf_token, Origin: 'http://127.0.0.1:5173' },
    data: { username: 'e2e_accountant', password },
  });
  expect(auth.ok()).toBe(true);
  await page.goto('/profile');
  const other = await context.newPage();
  await other.goto('/management');
  await expect(other.getByRole('heading', { name: 'Обзор', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Выйти из аккаунта' }).click();
  await page
    .getByRole('dialog', { name: 'Выйти из CP Time?' })
    .getByRole('button', { name: 'Выйти', exact: true })
    .click();
  await expect(page.getByRole('heading', { name: 'Вход в CP Time' })).toBeVisible();
  await expect(other.getByRole('heading', { name: 'Вход в CP Time' })).toBeVisible();
  expect((await page.request.get('/api/v1/auth/me/')).status()).toBe(403);
  await context.close();
});
