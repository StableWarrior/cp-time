import { test, expect, type Page, type BrowserContext, type Locator } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
const password = 'CpTime-browser-test-only-7!passphrase';
const createdPassword = 'Admin-ui-test-only-8!passphrase';
let cookies: Awaited<ReturnType<BrowserContext['cookies']>>;
async function login(context: BrowserContext, username: string) {
  const token = (await (await context.request.get('/api/v1/auth/csrf/')).json()).csrf_token;
  const result = await context.request.post('/api/v1/auth/login/', {
    headers: { 'X-CSRFToken': token, Origin: 'http://127.0.0.1:3000' },
    data: { username, password },
  });
  expect(result.status()).toBe(200);
}
async function post(context: BrowserContext, path: string, data: unknown) {
  const token = (await (await context.request.get('/api/v1/auth/csrf/')).json()).csrf_token;
  return context.request.post(path, {
    headers: { 'X-CSRFToken': token, Origin: 'http://127.0.0.1:3000' },
    data,
  });
}
async function choose(page: Page, parent: Locator, title: string, term: string, name: RegExp) {
  await parent.getByRole('button', { name: title, exact: true }).click();
  const dialog = page.getByRole('dialog', { name: `Выбор: ${title}`, exact: true });
  const search = dialog.getByRole('textbox', { name: `Поиск: ${title}` });
  if (await search.count()) await search.fill(term);
  await dialog.getByRole('button', { name }).click();
  await expect(dialog).not.toBeVisible();
}
async function save(page: Page, dialog: Locator, label = 'Сохранить') {
  await dialog.getByLabel('Основание изменения').fill('Проверка интерфейса на изолированной базе');
  await dialog.getByRole('button', { name: label, exact: true }).click();
  await expect(dialog).not.toBeVisible();
}
async function openAccount(page: Page, name: string) {
  await page.goto('/management/users');
  await page.getByLabel('Поиск учётных записей').fill(name);
  await page.getByRole('button', { name: new RegExp(`^${name}`) }).click();
  const drawer = page.getByRole('dialog', { name: 'Доступ пользователя', exact: true });
  await expect(drawer.getByRole('heading', { name, exact: true })).toBeVisible();
  return drawer;
}
test.beforeAll(async ({ browser }, info) => {
  const path = join(info.project.outputDir, 'management-session.json');
  try {
    cookies = JSON.parse(await readFile(path, 'utf8'));
    return;
  } catch (e) {
    if ((e as NodeJS.ErrnoException).code !== 'ENOENT') throw e;
  }
  const context = await browser.newContext({ baseURL: 'http://127.0.0.1:3000' });
  await login(context, 'e2e_admin');
  cookies = await context.cookies();
  await mkdir(info.project.outputDir, { recursive: true });
  await writeFile(path, JSON.stringify(cookies), { mode: 0o600 });
  await context.close();
});
test.beforeEach(async ({ page }) => {
  await page.context().addCookies(cookies);
});

test('управление: создание учётки, роли, область, пароль и блокировка', async ({ page }) => {
  await page.goto('/management/users');
  await page.getByRole('button', { name: 'Создать учётку' }).click();
  const dialog = page.getByRole('dialog', { name: 'Новая учётная запись', exact: true });
  await dialog.getByRole('button', { name: 'Сохранить', exact: true }).click();
  await expect(dialog.getByText('Заполните поле.').first()).toBeVisible();
  await dialog.getByLabel('Логин').fill('ui.manager');
  await dialog.getByLabel('Email').fill('manager@example.test');
  await dialog.getByLabel('Пароль').fill(createdPassword);
  await dialog.getByRole('checkbox', { name: 'Руководитель', exact: true }).check();
  await save(page, dialog);
  let drawer = await openAccount(page, 'ui.manager');
  await drawer.getByRole('button', { name: 'Изменить область' }).click();
  const scopes = page.getByRole('dialog', { name: 'Область руководителя', exact: true });
  await scopes.getByRole('button', { name: 'Добавить подразделение' }).click();
  await choose(page, scopes, 'Подразделение 1', 'Разработка', /Разработка информационных систем/);
  await scopes.getByRole('checkbox', { name: 'Включая дочерние' }).check();
  await save(page, scopes);
  await expect(
    drawer.getByText('Разработка информационных систем и дочерние подразделения'),
  ).toBeVisible();
  await drawer.getByRole('button', { name: 'Сменить пароль' }).click();
  const pwd = page.getByRole('dialog', { name: 'Установить новый пароль', exact: true });
  await pwd.getByLabel('Новый пароль').fill(`${createdPassword}2`);
  await save(page, pwd);
  await drawer.getByRole('button', { name: 'Заблокировать', exact: true }).click();
  await save(page, page.getByRole('dialog', { name: 'Заблокировать учётку', exact: true }));
  await expect(drawer.getByRole('button', { name: 'Разблокировать', exact: true })).toBeVisible();
  await drawer.getByRole('button', { name: 'Разблокировать', exact: true }).click();
  await save(page, page.getByRole('dialog', { name: 'Разблокировать учётку', exact: true }));
  const users = await (await page.request.get('/api/v1/users/?search=ui.manager')).json();
  expect(users.results[0].roles).toEqual(['EMPLOYEE', 'MANAGER']);
  expect(users.results[0].is_active).toBe(true);
  drawer = await openAccount(page, 'e2e_admin');
  await drawer.getByRole('button', { name: 'Заблокировать', exact: true }).click();
  const last = page.getByRole('dialog', { name: 'Заблокировать учётку', exact: true });
  await last.getByLabel('Основание изменения').fill('Проверка защиты последнего администратора');
  await last.getByRole('button', { name: 'Сохранить', exact: true }).click();
  await expect(
    last.getByText('Нельзя отключить последнего активного администратора.'),
  ).toBeVisible();
});

test('управление: атомарное создание сотрудника и смена привязки учётки', async ({ page }) => {
  await page.goto('/management/employees');
  await page.getByRole('button', { name: 'Добавить сотрудника' }).click();
  const dialog = page.getByRole('dialog', { name: 'Новый сотрудник', exact: true });
  await dialog.getByLabel('Фамилия').fill('Проверочный');
  await dialog.getByLabel('Имя').fill('МВП');
  await dialog.getByLabel('Табельный номер').fill('UI-001');
  await dialog.getByLabel('Дата приёма').fill('2026-11-01');
  await choose(page, dialog, 'Подразделение', 'Разработка', /Разработка информационных систем/);
  await choose(page, dialog, 'Должность', 'Инженер', /Инженер/);
  await choose(page, dialog, 'График работы', '', /Рабочий день|8 часов|Норма/);
  await dialog.getByLabel('Логин сотрудника').fill('ui.employee');
  await dialog.getByLabel('Email сотрудника').fill('employee@example.test');
  await dialog.getByLabel('Пароль сотрудника').fill(createdPassword);
  await save(page, dialog);
  await page.getByLabel('Поиск сотрудников').fill('UI-001');
  await page.getByRole('button', { name: /Проверочный МВП/ }).click();
  let card = page.getByRole('dialog', { name: 'Карточка сотрудника', exact: true });
  await expect(card.getByText('Учётная запись привязана.')).toBeVisible();
  await card.getByRole('button', { name: 'Привязать учётку' }).click();
  let link = page.getByRole('dialog', { name: 'Учётная запись сотрудника', exact: true });
  await expect(link.getByRole('button', { name: 'Учётная запись', exact: true })).toContainText(
    'ui.employee',
  );
  await link.getByRole('button', { name: 'Учётная запись', exact: true }).click();
  await page
    .getByRole('dialog', { name: 'Выбор: Учётная запись', exact: true })
    .getByRole('button', { name: 'Снять выбор' })
    .click();
  await save(page, link);
  await page.getByRole('button', { name: /Проверочный МВП/ }).click();
  card = page.getByRole('dialog', { name: 'Карточка сотрудника', exact: true });
  await expect(card.getByText('Учётная запись не привязана.')).toBeVisible();
  await card.getByRole('button', { name: 'Привязать учётку' }).click();
  link = page.getByRole('dialog', { name: 'Учётная запись сотрудника', exact: true });
  await choose(page, link, 'Учётная запись', 'ui.employee', /^ui.employee$/);
  await save(page, link);
  const employees = await (await page.request.get('/api/v1/employees/?search=UI-001')).json();
  expect(employees.count).toBe(1);
  expect(employees.results[0].user_id).not.toBeNull();
});

test('управление: назначение согласующего конкретному табелю', async ({ page }) => {
  await page.goto('/management/timesheets');
  await page.getByLabel('Месяц табеля').fill('2026-11');
  await page.getByLabel('Поиск табеля').fill('E2E-001');
  await expect(page.getByText('1–1 из 1')).toBeVisible();
  await page.getByRole('button', { name: 'Назначить', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: 'Назначить согласующего', exact: true });
  await choose(page, dialog, 'Согласующий', 'e2e_manager', /^e2e_manager$/);
  await save(page, dialog);
  const result = await (
    await page.request.get('/api/v1/timesheets/?search=E2E-001&month=2026-11-01')
  ).json();
  const manager = await (await page.request.get('/api/v1/users/?search=e2e_manager')).json();
  expect(result.results[0].approver_id).toBe(manager.results[0].id);
});

test('управление: новая версия правил, примеры и явное утверждение', async ({ page }) => {
  await page.goto('/management/calculation-rules');
  await page.getByRole('button', { name: 'Создать версию' }).click();
  const form = page.getByRole('dialog', { name: 'Новая версия расчёта', exact: true });
  await form.getByLabel('Код версии').fill('UI_RULE');
  await form.getByLabel('Описание').fill('Версия только для браузерной проверки');
  await save(page, form);
  await page.getByRole('button', { name: 'DAILY_PROPORTIONAL_V1', exact: true }).click();
  const detail = page.getByRole('dialog', { name: 'Правила расчёта', exact: true });
  await expect(detail.getByText('7 приведённых ч').first()).toBeVisible();
  await expect(detail.getByText('По записям: 3,5 + 3,5 ч')).toBeVisible();
  await detail.getByRole('button', { name: 'Утвердить правила' }).click();
  const approve = page.getByRole('dialog', { name: 'Утвердить расчётные правила', exact: true });
  await approve
    .getByLabel('Основание изменения')
    .fill('Проверка утверждения только в изолированной базе');
  await approve.getByRole('button', { name: 'Утвердить версию' }).click();
  await expect(approve.getByText('Подтвердите решение.')).toBeVisible();
  await approve.getByRole('checkbox').check();
  await approve.getByRole('button', { name: 'Утвердить версию' }).click();
  await expect(approve).not.toBeVisible();
  await expect(detail.getByRole('button', { name: 'Утвердить правила' })).toHaveCount(0);
  await expect(detail.getByText('Утверждена', { exact: true })).toBeVisible();
});

test('управление: открыть месяц, подготовить полный состав и показать ограничения закрытия', async ({
  page,
}) => {
  await page.goto('/management/periods');
  await page.getByRole('button', { name: 'Открыть месяц', exact: true }).click();
  const form = page.getByRole('dialog', { name: 'Открыть отчётный месяц', exact: true });
  await form.getByLabel('Отчётный месяц').fill('2026-12');
  await choose(page, form, 'Версия расчёта', '', /^UI_RULE/);
  await save(page, form);
  await page.getByRole('button', { name: 'декабрь 2026 г.', exact: true }).click();
  const drawer = page.getByRole('dialog', { name: 'Управление месяцем', exact: true });
  await expect(drawer.getByText('Версия расчётных правил ещё не утверждена.')).toBeVisible();
  await expect(drawer.getByRole('button', { name: 'Закрыть месяц', exact: true })).toBeDisabled();
  await drawer.getByRole('button', { name: 'Подготовить состав', exact: true }).click();
  await save(
    page,
    page.getByRole('dialog', { name: 'Подготовить состав табелей', exact: true }),
    'Подготовить состав табелей',
  );
  const periods = await (await page.request.get('/api/v1/periods/?month=2026-12-01')).json();
  const ready = await (
    await page.request.get(`/api/v1/periods/${periods.results[0].id}/readiness/`)
  ).json();
  expect(ready.prepared_count).toBe(ready.expected_count);
  expect(ready.missing_count).toBe(0);
  expect(ready.expected_count).toBe(26);
});

test('управление: закрытие готового месяца, окончательный XLSX и повторное открытие', async ({
  page,
  browser,
}) => {
  await page.goto('/management/periods');
  await page.getByRole('button', { name: 'февраль 2024 г.', exact: true }).click();
  const drawer = page.getByRole('dialog', { name: 'Управление месяцем', exact: true });
  await expect(drawer.getByRole('button', { name: 'Закрыть месяц', exact: true })).toBeEnabled();
  await drawer.getByRole('button', { name: 'Закрыть месяц', exact: true }).click();
  const form = page.getByRole('dialog', { name: 'Закрыть отчётный месяц', exact: true });
  await form.getByRole('checkbox').check();
  await save(page, form, 'Закрыть отчётный месяц');
  await expect(drawer.getByText('Закрыт', { exact: true })).toBeVisible();
  const result = await post(page.context(), '/api/v1/reports/export-xlsx/', {
    month: '2024-02-01',
    kind: 'bundle',
    final: true,
  });
  expect(result.status()).toBe(200);
  expect(result.headers()['content-type']).toContain('spreadsheetml.sheet');
  const access = await openAccount(page, 'e2e_accountant');
  await access.getByRole('button', { name: 'Право повторного открытия', exact: true }).click();
  const permission = page.getByRole('dialog', {
    name: 'Право повторного открытия месяца',
    exact: true,
  });
  await permission.getByRole('checkbox').check();
  await save(page, permission);
  const context = await browser.newContext({ baseURL: 'http://127.0.0.1:3000' });
  await login(context, 'e2e_accountant');
  const accountant = await context.newPage();
  await accountant.goto('/management/periods');
  await accountant.getByRole('button', { name: 'февраль 2024 г.', exact: true }).click();
  await accountant.getByRole('button', { name: 'Повторно открыть', exact: true }).click();
  const reopen = accountant.getByRole('dialog', { name: 'Повторно открыть месяц', exact: true });
  await reopen.getByRole('checkbox').check();
  await save(accountant, reopen, 'Повторно открыть месяц');
  await expect(
    accountant
      .getByRole('dialog', { name: 'Управление месяцем', exact: true })
      .getByText('Открыт', { exact: true }),
  ).toBeVisible();
  await context.close();
});

test('управление: конфликт ревизии не перезаписывает доступ и потеря сети не повторяет действие', async ({
  page,
}) => {
  const drawer = await openAccount(page, 'ui.manager');
  await drawer.getByRole('button', { name: 'Изменить роли' }).click();
  const form = page.getByRole('dialog', { name: 'Изменить роли', exact: true });
  const account = (await (await page.request.get('/api/v1/users/?search=ui.manager')).json())
    .results[0];
  expect(
    (
      await post(page.context(), `/api/v1/users/${account.id}/set-password/`, {
        expected_revision: account.revision,
        reason: 'Вторая сессия',
        password: createdPassword,
      })
    ).status(),
  ).toBe(200);
  await form.getByLabel('Основание изменения').fill('Проверка конфликта');
  await form.getByRole('button', { name: 'Сохранить', exact: true }).click();
  await expect(
    form.getByText('Данные изменились. Обновите страницу и повторите действие.'),
  ).toBeVisible();
  await expect(form.getByRole('button', { name: 'Сохранить', exact: true })).toBeDisabled();
  await expect(form.getByLabel('Основание изменения')).toHaveValue('Проверка конфликта');
  await form.getByRole('button', { name: 'Закрыть и обновить список' }).click();
  await drawer.getByRole('button', { name: 'Сменить пароль' }).click();
  const pwd = page.getByRole('dialog', { name: 'Установить новый пароль', exact: true });
  await pwd.getByLabel('Новый пароль').fill(createdPassword);
  await pwd.getByLabel('Основание изменения').fill('Проверка потери соединения');
  await page.context().setOffline(true);
  await expect(pwd.getByRole('button', { name: 'Сохранить', exact: true })).toBeDisabled();
  await page.context().setOffline(false);
  await page.route('**/api/v1/users/*/set-password/', (route) => route.abort('failed'));
  await pwd.getByRole('button', { name: 'Сохранить', exact: true }).click();
  await expect(pwd.getByText(/Ответ сервера не получен/)).toBeVisible();
  await expect(pwd.getByRole('button', { name: 'Сохранить', exact: true })).toBeDisabled();
});

test('управление: бухгалтер не меняет учётки и не утверждает правила', async ({ browser }) => {
  const context = await browser.newContext({ baseURL: 'http://127.0.0.1:3000' });
  await login(context, 'e2e_accountant');
  const page = await context.newPage();
  await page.goto('/management/users');
  await expect(page.getByRole('heading', { name: 'Раздел доступен администратору' })).toBeVisible();
  expect((await context.request.get('/api/v1/users/')).status()).toBe(403);
  await page.goto('/management/calculation-rules');
  await expect(page.getByRole('button', { name: 'Создать версию' })).toHaveCount(0);
  await page.getByRole('button', { name: 'UI_RULE', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Утвердить правила' })).toHaveCount(0);
  await context.close();
});

for (const theme of ['light', 'dark'])
  for (const size of [
    { width: 1280, height: 720 },
    { width: 1440, height: 900 },
    { width: 1920, height: 1080 },
    { width: 360, height: 800 },
    { width: 390, height: 844 },
    { width: 430, height: 932 },
  ]) {
    test(`управление ${theme} ${size.width}: формы, правила и доступность`, async ({ page }) => {
      const errors: string[] = [];
      page.on('pageerror', (e) => errors.push(e.message));
      await page.setViewportSize(size);
      await page.addInitScript((t) => localStorage.setItem('cp-time.theme', t), theme);
      await page.goto('/management/employees');
      await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
      await page.getByRole('button', { name: 'Добавить сотрудника' }).click();
      const form = page.getByRole('dialog', { name: 'Новый сотрудник', exact: true });
      await expect(form).toBeVisible();
      await form.getByLabel('Фамилия').fill('Несохранённая');
      await form.getByRole('button', { name: 'Отмена', exact: true }).click();
      const confirm = page.getByRole('dialog', {
        name: 'Отменить несохранённые изменения?',
        exact: true,
      });
      await expect(confirm).toBeVisible();
      await confirm.getByRole('button', { name: 'Продолжить ввод' }).click();
      await expect(form.getByLabel('Фамилия')).toHaveValue('Несохранённая');
      expect(
        (await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze())
          .violations,
      ).toEqual([]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
        true,
      );
      await mkdir('docs/screenshots', { recursive: true });
      await page.screenshot({
        path: `docs/screenshots/management-form-${theme}-${size.width}.png`,
        fullPage: true,
      });
      await form.getByRole('button', { name: 'Отмена', exact: true }).click();
      await page
        .getByRole('dialog', { name: 'Отменить несохранённые изменения?', exact: true })
        .getByRole('button', { name: 'Отменить изменения' })
        .click();
      await page.goto('/management/calculation-rules');
      await page.getByRole('button', { name: 'DAILY_PROPORTIONAL_V1', exact: true }).click();
      await expect(page.getByText('Примеры этой версии')).toBeVisible();
      const ruleBody = page.getByRole('region', { name: 'Правила расчёта', exact: true });
      await ruleBody.focus();
      await expect(ruleBody).toBeFocused();
      if (await ruleBody.evaluate((el) => el.scrollHeight > el.clientHeight)) {
        await page.keyboard.press('ArrowDown');
        await expect.poll(() => ruleBody.evaluate((el) => el.scrollTop)).toBeGreaterThan(0);
      }
      expect(
        (await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze())
          .violations,
      ).toEqual([]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
        true,
      );
      await page.screenshot({
        path: `docs/screenshots/management-rules-${theme}-${size.width}.png`,
        fullPage: true,
      });
      expect(errors).toEqual([]);
    });
  }
