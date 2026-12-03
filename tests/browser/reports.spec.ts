import { test, expect, type Page, type BrowserContext } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
let cookies: Awaited<ReturnType<BrowserContext['cookies']>>;
async function report(page: Page, query = '') {
  const response = await page.request.get(`/api/v1/reports/monthly/?month=2026-11-01${query}`);
  expect(response.ok()).toBe(true);
  return response.json();
}
async function search(page: Page, value: string) {
  await page.getByLabel('Сотрудник', { exact: true }).fill(value);
  await expect(page.getByLabel('Итог всего отчёта')).toBeVisible();
}
async function openDay(page: Page) {
  const cell = page.getByRole('button', { name: 'E2E-002, 6 ноября, 7:40 ч:мм', exact: true });
  await cell.click();
  await expect(page.getByRole('dialog', { name: 'Записи выбранного дня' })).toBeVisible();
  return cell;
}
test.beforeAll(async ({ browser }, info) => {
  const file = join(info.project.outputDir, 'reports-session.json');
  try {
    cookies = JSON.parse(await readFile(file, 'utf8'));
    return;
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== 'ENOENT') throw error;
  }
  const context = await browser.newContext({ baseURL: 'http://127.0.0.1:3000' });
  const page = await context.newPage();
  const token = (await (await page.request.get('/api/v1/auth/csrf/')).json()).csrf_token;
  expect(
    (
      await page.request.post('/api/v1/auth/login/', {
        headers: { 'X-CSRFToken': token, Origin: 'http://127.0.0.1:3000' },
        data: { username: 'e2e_manager', password: 'CpTime-browser-test-only-7!passphrase' },
      })
    ).ok(),
  ).toBe(true);
  cookies = await context.cookies();
  await mkdir(info.project.outputDir, { recursive: true });
  await writeFile(file, JSON.stringify(cookies), { mode: 0o600 });
  await context.close();
});
test.beforeEach(async ({ page }) => {
  await page.context().addCookies(cookies);
  await page.goto('/management/reports/monthly');
  await expect(page.getByRole('heading', { name: 'Месячный отчёт', exact: true })).toBeVisible();
  await page.getByLabel('Отчётный месяц').fill('2026-11');
  await expect(page.getByLabel('Итог всего отчёта')).toBeVisible();
});
test('месячный отчёт: область, итоги всей выборки и пагинация', async ({ page }) => {
  // E2E-000 belongs to the separate PWA mutation scenarios in a full suite run.
  await search(page, 'Сотрудник');
  await expect(page.getByText('1–10 из 23')).toBeVisible();
  await expect(page.getByLabel('Итог всего отчёта')).toHaveText('15:10 ч:мм');
  const first = await report(page, '&search=Сотрудник&page_size=10');
  const second = await report(page, '&search=Сотрудник&page_size=10&page=2');
  expect(first.input_hash).toBe(second.input_hash);
  expect(first.total).toEqual({ minutes: 910, hours: '15:10' });
  expect(second.total).toEqual(first.total);
  expect(
    first.entries.every(
      (entry: { id: number }) =>
        !second.entries.some((other: { id: number }) => other.id === entry.id),
    ),
  ).toBe(true);
  await page.getByRole('button', { name: 'Следующая страница' }).click();
  await expect(page.getByText('11–20 из 23')).toBeVisible();
  await expect(page.getByLabel('Итог всего отчёта')).toHaveText('15:10 ч:мм');
  await page.getByText('Итоги по сотрудникам и подразделениям', { exact: true }).click();
  await expect(page.locator('.report-subtotals').getByText('№ E2E-023')).toBeVisible();
  await search(page, 'E2E-024');
  await expect(page.getByRole('heading', { name: 'Подходящих табелей нет' })).toBeVisible();
  await expect(page.getByLabel('Итог всего отчёта')).toHaveText('0:00 ч:мм');
});
test('месячная матрица: строки, сумма записей дня, детализация и фокус', async ({ page }) => {
  await search(page, 'E2E-002');
  await expect(page.getByText('1–1 из 1')).toBeVisible();
  await page.getByRole('button', { name: 'Развернуть строки E2E-002' }).focus();
  await page.keyboard.press('Space');
  await expect(page.getByRole('button', { name: 'Свернуть строки E2E-002' })).toBeFocused();
  await expect(
    page.getByRole('table').getByText('Портал цифровых услуг и межведомственного взаимодействия'),
  ).toBeVisible();
  const cell = await openDay(page);
  const dialog = page.getByRole('dialog');
  await expect(dialog.getByText('7:40', { exact: false })).toBeVisible();
  await expect(dialog.getByText('1–20 из 23')).toBeVisible();
  await dialog.getByRole('button', { name: 'Следующая страница' }).click();
  await expect(dialog.getByText('21–23 из 23')).toBeVisible();
  await expect(dialog.locator('.review-entries > li')).toHaveCount(3);
  await expect(
    dialog.getByText('Тестовая запись: проверка интерфейса на отдельной базе.').first(),
  ).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(cell).toBeFocused();
});
test('фильтры направлений и тарифа: фактические минуты без коэффициентов', async ({ page }) => {
  await search(page, 'E2E-023');
  await expect(page.getByLabel('Итог всего отчёта')).toHaveText('0:50 ч:мм');
  await page.getByRole('button', { name: 'Раскрыть все строки' }).click();
  await expect(page.getByRole('table').getByRole('row')).toHaveCount(4);
  await page.getByRole('button', { name: 'Направления и тариф' }).click();
  await page.getByRole('button', { name: 'Тариф', exact: true }).click();
  const rates = page.getByRole('dialog', { name: 'Тариф', exact: true });
  await expect(rates.getByLabel('Поиск: Тариф')).toBeFocused();
  await rates.getByRole('button').filter({ hasText: 'OVERTIME' }).click();
  await expect(page.getByLabel('Итог всего отчёта')).toHaveText('0:30 ч:мм');
  await page.getByRole('button', { name: 'Сервис / проект', exact: true }).click();
  const services = page.getByRole('dialog', { name: 'Сервис / проект', exact: true });
  await expect(services.getByText('1–20 из 25')).toBeVisible();
  await services.getByRole('button', { name: 'Следующая страница' }).click();
  await expect(services.getByText('21–25 из 25')).toBeVisible();
  await services.getByLabel('Поиск: Сервис / проект').fill('a-portal');
  await services.getByRole('button').filter({ hasText: 'a-portal' }).click();
  await expect(page.getByLabel('Итог всего отчёта')).toHaveText('0:30 ч:мм');
  await page.getByRole('button', { name: 'Сервис / проект', exact: true }).click();
  await services.getByRole('button', { name: 'Не распределено', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Подходящих табелей нет' })).toBeVisible();
  await page.getByRole('button', { name: 'Сбросить фильтры' }).click();
  await expect(page.getByText('1–10 из 24')).toBeVisible();
  await expect(page.getByLabel('Сотрудник', { exact: true })).toHaveValue('');
});
test('подразделение и статус используют реальные справочники и API', async ({ page }) => {
  await page.getByRole('button', { name: 'Подразделение', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: 'Подразделение', exact: true });
  await expect(dialog.getByRole('button').filter({ hasText: 'Другое подразделение' })).toHaveCount(
    0,
  );
  await dialog.getByRole('button').filter({ hasText: 'Разработка информационных систем' }).click();
  await expect(page.getByText('1–10 из 24')).toBeVisible();
  await search(page, 'E2E-001');
  await expect(page.getByText('1–1 из 1')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Развернуть строки E2E-001' })).toBeDisabled();
  await page.getByRole('combobox', { name: 'Статус табелей в отчёте' }).click();
  await page.getByRole('option', { name: 'Закрыт', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Подходящих табелей нет' })).toBeVisible();
});
test('високосный февраль: 29 дней, две записи 1:01 + 0:29', async ({ page }) => {
  await page.getByLabel('Отчётный месяц').fill('2024-02');
  await expect(page.getByLabel('Итог всего отчёта')).toHaveText('1:30 ч:мм');
  await expect(page.getByRole('columnheader')).toHaveCount(36);
  await page.getByRole('button', { name: 'E2E-023, 29 февраля, 1:30 ч:мм', exact: true }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog.locator('.review-entries > li')).toHaveCount(2);
  await expect(dialog.getByText('1 ч 1 мин', { exact: true })).toBeVisible();
  await expect(dialog.getByText('0 ч 29 мин', { exact: true })).toBeVisible();
});
test('закрытый месяц: снимки и просмотр записей без редактирования', async ({ page }) => {
  await page.getByLabel('Отчётный месяц').fill('2026-08');
  await expect(page.getByText('Снимок закрытого месяца', { exact: true })).toBeVisible();
  await expect(page.getByLabel('Итог всего отчёта')).toHaveText('48:00 ч:мм');
  await page.getByRole('button', { name: 'E2E-002, 5 августа, 2:00 ч:мм', exact: true }).click();
  await expect(
    page.getByRole('dialog').getByText('Записи из снимка закрытого месяца.', { exact: false }),
  ).toBeVisible();
  await expect(
    page.getByRole('dialog').getByRole('button', { name: /Изменить|Сохранить|Удалить/ }),
  ).toHaveCount(0);
});
test('неоткрытый месяц и потеря сети', async ({ page }) => {
  await page.getByLabel('Отчётный месяц').fill('2025-01');
  await expect(
    page.getByText('Период ещё не открыт. Данные появятся после подготовки табелей.'),
  ).toBeVisible();
  await expect(page.getByLabel('Итог всего отчёта')).toHaveText('0:00 ч:мм');
  await page.context().setOffline(true);
  await expect(page.getByRole('button', { name: 'Обновить', exact: true })).toBeDisabled();
  await page.context().setOffline(false);
  await expect(page.getByRole('button', { name: 'Обновить', exact: true })).toBeEnabled();
});
test('ошибка чтения отчёта и повтор после восстановления связи', async ({ page }) => {
  await page.route('**/api/v1/reports/monthly/**', (route) => route.abort('failed'));
  await page.getByLabel('Отчётный месяц').fill('2026-10');
  await expect(
    page.getByText('Нет связи с сервером. Проверьте интернет и повторите запрос.'),
  ).toBeVisible();
  await page.unroute('**/api/v1/reports/monthly/**');
  await page.getByRole('button', { name: 'Повторить', exact: true }).click();
  await expect(page.getByLabel('Итог всего отчёта')).toHaveText('2:00 ч:мм');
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
    test(`месячный отчёт ${theme} ${size.width}: темы, доступность и прокрутка`, async ({
      page,
    }) => {
      const errors: string[] = [];
      page.on('pageerror', (error) => errors.push(error.message));
      page.on('console', (message) => {
        if (message.type() === 'error') errors.push(message.text());
      });
      await page.setViewportSize(size);
      await page.emulateMedia({ colorScheme: theme, reducedMotion: 'reduce' });
      await page.addInitScript((value) => localStorage.setItem('cp-time.theme', value), theme);
      await page.reload();
      await expect(page.getByRole('button', { name: 'Развернуть строки E2E-002' })).toBeVisible();
      async function capture(name: string) {
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
          true,
        );
        expect(
          (await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze())
            .violations,
        ).toEqual([]);
        if (name === 'day') {
          const box = await page.getByRole('dialog').boundingBox();
          expect(box!.y).toBeGreaterThanOrEqual(0);
          expect(box!.y + box!.height).toBeLessThanOrEqual(size.height + 1);
        } else await page.evaluate(() => window.scrollTo(0, 0));
        await page.screenshot({
          path: `docs/screenshots/report-${name}-${theme}-${size.width}.png`,
          fullPage: name !== 'day',
        });
      }
      await capture('matrix');
      const scroller = page.locator('.report-matrix .ui-table-scroll');
      const metrics = await scroller.evaluate((node) => ({
        client: node.clientWidth,
        scroll: node.scrollWidth,
      }));
      expect(metrics.scroll).toBeGreaterThan(metrics.client);
      const pinned = page.getByRole('table').locator('tbody tr').first().locator('td').first();
      const before = await pinned.boundingBox();
      await scroller.evaluate((node) => {
        node.scrollLeft = 600;
        node.scrollTop = 150;
      });
      const after = await pinned.boundingBox();
      expect(Math.abs(before!.x - after!.x)).toBeLessThan(2);
      const headerPosition = await page
        .getByRole('columnheader')
        .first()
        .evaluate((node) => getComputedStyle(node).position);
      expect(headerPosition).toBe('sticky');
      await scroller.evaluate((node) => {
        node.scrollLeft = 0;
        node.scrollTop = 0;
      });
      await page.getByRole('button', { name: 'Развернуть строки E2E-002' }).click();
      await capture('expanded');
      const cell = await openDay(page);
      await capture('day');
      await page.keyboard.press('Escape');
      await expect(cell).toBeFocused();
      expect(errors).toEqual([]);
    });
  }
