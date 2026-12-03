import { test, expect, type Page, type BrowserContext } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
const password = 'CpTime-browser-test-only-7!passphrase';
let cookies: Awaited<ReturnType<BrowserContext['cookies']>>;
async function csrf(page: Page) {
  return (await (await page.request.get('/api/v1/auth/csrf/')).json()).csrf_token;
}
async function post(page: Page, path: string, data: unknown) {
  return page.request.post(path, {
    headers: { 'X-CSRFToken': await csrf(page), Origin: 'http://127.0.0.1:3000' },
    data,
  });
}
async function sheet(page: Page, number: string) {
  const response = await page.request.get(
    `/api/v1/timesheets/approval-queue/?month=2026-11-01&search=${number}`,
  );
  expect(response.ok()).toBe(true);
  return (await response.json()).results[0];
}
async function openSheet(page: Page, number: string) {
  await page.getByLabel('Сотрудник', { exact: true }).fill(number);
  const row = page.getByRole('row').filter({ hasText: number });
  await expect(row).toHaveCount(1);
  await row.getByRole('button').click();
  await expect(page.getByRole('dialog', { name: 'Табель сотрудника', exact: true })).toBeVisible();
  await expect(page.getByText('Фактическое время', { exact: true })).toBeVisible();
}
test.beforeAll(async ({ browser }, info) => {
  // Reuse the same real session when Playwright restarts a worker after a failed test.
  // The output directory is cleared per run and excluded from version control.
  const file = join(info.project.outputDir, 'approvals-session.json');
  try {
    cookies = JSON.parse(await readFile(file, 'utf8'));
    return;
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== 'ENOENT') throw error;
  }

  const context = await browser.newContext({ baseURL: 'http://127.0.0.1:3000' });
  const page = await context.newPage();
  expect(
    (await post(page, '/api/v1/auth/login/', { username: 'e2e_manager', password })).ok(),
  ).toBe(true);
  cookies = await context.cookies();
  await mkdir(info.project.outputDir, { recursive: true });
  await writeFile(file, JSON.stringify(cookies), { mode: 0o600 });
  await context.close();
});
test.beforeEach(async ({ page }) => {
  await page.context().addCookies(cookies);
  await page.goto('/management/approvals');
  await expect(page.getByRole('heading', { name: 'Согласования', exact: true })).toBeVisible();
  await page.getByLabel('Отчётный месяц').fill('2026-11');
});
test('очередь: область, пагинация, поиск и сброс выбора', async ({ page }) => {
  await expect(page.getByText('1–20 из 22')).toBeVisible();
  await page.getByRole('checkbox', { name: 'Выбрать все доступные табели на странице' }).check();
  await expect(page.getByText('Выбрано: 20')).toBeVisible();
  await page.getByRole('button', { name: 'Следующая страница' }).click();
  await expect(page.getByText('21–22 из 22')).toBeVisible();
  await expect(page.getByRole('region', { name: 'Выбранные табели' })).toHaveCount(0);
  await page.getByLabel('Сотрудник', { exact: true }).fill('E2E-024');
  await expect(page.getByRole('heading', { name: 'Подходящих табелей нет' })).toBeVisible();
  await page.getByRole('combobox', { name: 'Область очереди' }).click();
  await page.getByRole('option', { name: 'Вся моя область' }).click();
  await expect(page.getByRole('heading', { name: 'Подходящих табелей нет' })).toBeVisible();
  expect(await sheet(page, 'E2E-024')).toBeUndefined();
  await page.getByLabel('Сотрудник', { exact: true }).fill('E2E-001');
  await page.getByRole('tab', { name: 'Все', exact: true }).click();
  await expect(page.getByRole('checkbox', { name: 'Выбрать табель E2E-001' })).toBeDisabled();
});
test('детали: серверные итоги, нормы, записи, распределение и история', async ({ page }) => {
  await openSheet(page, 'E2E-002');
  const dialog = page.getByRole('dialog');
  await expect(dialog.getByText('7 ч 40 мин', { exact: true }).first()).toBeVisible();
  await expect(dialog.getByText('8 ч', { exact: true })).toBeVisible();
  await dialog.getByRole('tab', { name: 'Записи', exact: true }).click();
  await expect(dialog.getByText('1–20 из 23')).toBeVisible();
  await dialog.getByRole('button', { name: 'Следующая страница' }).click();
  await expect(dialog.getByText('21–23 из 23')).toBeVisible();
  await expect(
    dialog.getByText('Тестовая запись: проверка интерфейса на отдельной базе.').first(),
  ).toBeVisible();
  await dialog.getByRole('tab', { name: 'Распределение', exact: true }).click();
  await expect(dialog.getByText('100%', { exact: true })).toBeVisible();
  await dialog.getByRole('tab', { name: 'История', exact: true }).click();
  await expect(dialog.getByRole('heading', { name: 'Отправлен на согласование' })).toBeVisible();
});
test('согласование одного табеля и защита от повторного решения', async ({ page }) => {
  await openSheet(page, 'E2E-003');
  await page.getByRole('button', { name: 'Согласовать', exact: true }).click();
  const modal = page.getByRole('dialog', { name: 'Согласовать табель?', exact: true });
  await modal.getByLabel('Комментарий к решению').fill('Работы проверены руководителем');
  await modal.getByRole('button', { name: 'Согласовать', exact: true }).click();
  await expect(modal).toHaveCount(0);
  await expect(page.getByRole('dialog').getByText('Согласован', { exact: true })).toBeVisible();
  expect((await sheet(page, 'E2E-003')).status).toBe('APPROVED');
  await expect(page.getByRole('button', { name: 'Согласовать', exact: true })).toHaveCount(0);
});
test('возврат: обязательная причина, защита ввода, запись в историю', async ({ page }) => {
  await openSheet(page, 'E2E-004');
  await page.getByRole('button', { name: 'Вернуть на доработку', exact: true }).click();
  const modal = page.getByRole('dialog', { name: 'Вернуть табель на доработку?', exact: true });
  await modal.getByRole('button', { name: 'Вернуть на доработку', exact: true }).click();
  await expect(modal.getByText('Укажите причину возврата', { exact: true })).toBeVisible();
  await modal
    .getByRole('textbox', { name: 'Причина возврата', exact: true })
    .fill('Уточните описание работ за 6 ноября');
  await modal.getByRole('button', { name: 'Отмена', exact: true }).click();
  await page.getByRole('button', { name: 'Продолжить ввод', exact: true }).click();
  await expect(modal.getByRole('textbox', { name: 'Причина возврата', exact: true })).toHaveValue(
    'Уточните описание работ за 6 ноября',
  );
  await modal.getByRole('button', { name: 'Вернуть на доработку', exact: true }).click();
  await expect(modal).toHaveCount(0);
  expect((await sheet(page, 'E2E-004')).return_reason).toBe('Уточните описание работ за 6 ноября');
  await page.getByRole('tab', { name: 'История', exact: true }).click();
  await expect(
    page.getByRole('heading', { name: 'Возвращён на доработку', exact: true }),
  ).toBeVisible();
});
test('массовое согласование двух табелей', async ({ page }) => {
  for (const number of ['E2E-005', 'E2E-006'])
    await page.getByRole('checkbox', { name: `Выбрать табель ${number}`, exact: true }).check();
  await page.getByRole('button', { name: 'Согласовать выбранные', exact: true }).click();
  const modal = page.getByRole('dialog', { name: 'Согласовать табели: 2?', exact: true });
  await modal.getByRole('button', { name: 'Согласовать выбранные', exact: true }).click();
  await expect(modal).toHaveCount(0);
  for (const number of ['E2E-005', 'E2E-006'])
    expect((await sheet(page, number)).status).toBe('APPROVED');
});
test('конфликт массового решения сохраняет комментарий и не меняет второй табель', async ({
  page,
}) => {
  for (const number of ['E2E-007', 'E2E-008'])
    await page.getByRole('checkbox', { name: `Выбрать табель ${number}`, exact: true }).check();
  await page.getByRole('button', { name: 'Согласовать выбранные', exact: true }).click();
  const modal = page.getByRole('dialog', { name: 'Согласовать табели: 2?', exact: true });
  await modal.getByLabel('Комментарий к решению').fill('Комментарий при конфликте');
  const stale = await sheet(page, 'E2E-007');
  expect(
    (
      await post(page, `/api/v1/timesheets/${stale.id}/return/`, {
        expected_revision: stale.revision,
        reason: 'Конкурентный возврат',
      })
    ).ok(),
  ).toBe(true);
  await modal.getByRole('button', { name: 'Согласовать выбранные', exact: true }).click();
  await expect(modal.getByRole('heading', { name: 'Решение не подтверждено' })).toBeVisible();
  await expect(modal.getByLabel('Комментарий к решению')).toHaveValue('Комментарий при конфликте');
  await expect(
    modal.getByRole('button', { name: 'Согласовать выбранные', exact: true }),
  ).toBeDisabled();
  expect((await sheet(page, 'E2E-008')).status).toBe('PENDING_APPROVAL');
  await modal.getByRole('button', { name: 'Закрыть и обновить список' }).click();
  await page.getByRole('button', { name: 'Отменить ввод', exact: true }).click();
  await expect(modal).toHaveCount(0);
});
test('без сети решение недоступно, после восстановления доступно', async ({ page }) => {
  await openSheet(page, 'E2E-009');
  await page.context().setOffline(true);
  await expect(page.getByRole('button', { name: 'Согласовать', exact: true })).toBeDisabled();
  await page.context().setOffline(false);
  await expect(page.getByRole('button', { name: 'Согласовать', exact: true })).toBeEnabled();
});
test('одиночный конфликт сохраняет причину и требует свежую версию', async ({ page }) => {
  await openSheet(page, 'E2E-010');
  await page.getByRole('button', { name: 'Вернуть на доработку', exact: true }).click();
  const modal = page.getByRole('dialog', { name: 'Вернуть табель на доработку?', exact: true });
  await modal
    .getByRole('textbox', { name: 'Причина возврата', exact: true })
    .fill('Сохранить комментарий при конфликте');
  const current = await sheet(page, 'E2E-010');
  expect(
    (
      await post(page, `/api/v1/timesheets/${current.id}/approve/`, {
        expected_revision: current.revision,
        reason: 'Решение в другой вкладке',
      })
    ).ok(),
  ).toBe(true);
  await modal.getByRole('button', { name: 'Вернуть на доработку', exact: true }).click();
  await expect(modal.getByRole('heading', { name: 'Решение не подтверждено' })).toBeVisible();
  await expect(modal.getByRole('textbox', { name: 'Причина возврата', exact: true })).toHaveValue(
    'Сохранить комментарий при конфликте',
  );
  await expect(
    modal.getByRole('button', { name: 'Вернуть на доработку', exact: true }),
  ).toBeDisabled();
  await modal.getByRole('button', { name: 'Закрыть и обновить список' }).click();
  await page.getByRole('button', { name: 'Отменить ввод', exact: true }).click();
  await expect(modal).toHaveCount(0);
  await expect(page.getByRole('dialog').getByText('Согласован', { exact: true })).toBeVisible();
});
test('закрытый месяц доступен руководителю только для просмотра', async ({ page }) => {
  await page.getByRole('combobox', { name: 'Область очереди' }).click();
  await page.getByRole('option', { name: 'Вся моя область' }).click();
  await page.getByLabel('Отчётный месяц').fill('2026-08');
  await page.getByRole('tab', { name: 'Все', exact: true }).click();
  await openSheet(page, 'E2E-002');
  await expect(page.getByText('Период закрыт. Доступен только просмотр.')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Согласовать', exact: true })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Вернуть на доработку', exact: true })).toHaveCount(
    0,
  );
});
for (const theme of ['light', 'dark'] as const)
  for (const size of [
    { width: 1280, height: 720 },
    { width: 1440, height: 900 },
    { width: 1920, height: 1080 },
    { width: 360, height: 800 },
    { width: 390, height: 844 },
    { width: 430, height: 932 },
  ]) {
    test(`согласования ${theme} ${size.width}: адаптивность, темы, доступность`, async ({
      page,
    }) => {
      const errors: string[] = [];
      page.on('pageerror', (error) => errors.push(error.message));
      page.on('console', (message) => {
        if (message.type() === 'error') errors.push(message.text());
      });
      await page.setViewportSize(size);
      await page.emulateMedia({ colorScheme: theme, reducedMotion: 'reduce' });
      await page.addInitScript((theme) => localStorage.setItem('cp-time.theme', theme), theme);
      await page.reload();
      await expect(page.getByRole('checkbox', { name: 'Выбрать табель E2E-002' })).toBeVisible();
      async function capture(name: string) {
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
          true,
        );
        expect(
          (await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze())
            .violations,
        ).toEqual([]);
        if (name !== 'queue') {
          const box = await page.getByRole('dialog').boundingBox();
          expect(box).not.toBeNull();
          expect(box!.y).toBeGreaterThanOrEqual(0);
          expect(box!.y + box!.height).toBeLessThanOrEqual(size.height + 1);
        }
        await page.screenshot({
          path: `docs/screenshots/approvals-${name}-${theme}-${size.width}.png`,
          fullPage: name === 'queue',
        });
      }
      await capture('queue');
      await openSheet(page, 'E2E-002');
      await capture('review');
      await page.getByRole('button', { name: 'Вернуть на доработку', exact: true }).click();
      await expect(
        page.getByRole('textbox', { name: 'Причина возврата', exact: true }),
      ).toBeFocused();
      await capture('return');
      await page.keyboard.press('Escape');
      await expect(
        page.getByRole('button', { name: 'Вернуть на доработку', exact: true }),
      ).toBeFocused();
      expect(errors).toEqual([]);
    });
  }
