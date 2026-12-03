import { test, expect, type BrowserContext, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import { createHash } from 'node:crypto';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
let cookies: Awaited<ReturnType<BrowserContext['cookies']>>;
test.beforeAll(async ({ browser }, info) => {
  const file = join(info.project.outputDir, 'summary-session.json');
  try {
    cookies = JSON.parse(await readFile(file, 'utf8'));
    return;
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== 'ENOENT') throw error;
  }
  const context = await browser.newContext({ baseURL: 'http://127.0.0.1:3000' });
  const token = (await (await context.request.get('/api/v1/auth/csrf/')).json()).csrf_token;
  const response = await context.request.post('/api/v1/auth/login/', {
    headers: { 'X-CSRFToken': token, Origin: 'http://127.0.0.1:3000' },
    data: { username: 'e2e_manager', password: 'CpTime-browser-test-only-7!passphrase' },
  });
  expect(response.ok()).toBe(true);
  cookies = await context.cookies();
  await mkdir(info.project.outputDir, { recursive: true });
  await writeFile(file, JSON.stringify(cookies), { mode: 0o600 });
  await context.close();
});
test.beforeEach(async ({ page }) => {
  await page.context().addCookies(cookies);
  await page.goto('/management/reports/summary');
  await expect(page.getByRole('heading', { name: 'Свод за период', exact: true })).toBeVisible();
  await page.getByLabel('Начало периода').fill('2026-11-01');
  await page.getByLabel('Конец периода').fill('2026-11-30');
  await expect(page.getByLabel('Фактический итог свода')).toBeVisible();
});
async function search(page: Page, text: string) {
  await page.getByLabel('Сотрудник', { exact: true }).fill(text);
  await expect(page.getByRole('button', { name: 'Скачать свод XLSX' })).toBeEnabled();
}
test('свод: итоги всех страниц, группировка и область руководителя', async ({ page }) => {
  await search(page, 'Сотрудник');
  await expect(page.getByText('1–10 из 23')).toBeVisible();
  await expect(page.getByLabel('Фактический итог свода')).toHaveText('15:10');
  await expect(page.getByLabel('Приведённый итог свода')).toHaveText('15,416667');
  await page.getByRole('button', { name: 'Следующая страница' }).click();
  await expect(page.getByText('11–20 из 23')).toBeVisible();
  await expect(page.getByLabel('Приведённый итог свода')).toHaveText('15,416667');
  await search(page, 'E2E-023');
  await expect(page.getByText('1–1 из 1')).toBeVisible();
  await expect(page.getByLabel('Фактический итог свода')).toHaveText('0:50');
  await page.getByRole('combobox', { name: 'Группировка свода' }).click();
  await page.getByRole('option', { name: 'Сервис, концедент и вид работ', exact: true }).click();
  await expect(page.getByRole('columnheader', { name: 'Вид работ', exact: true })).toBeVisible();
  await search(page, 'E2E-024');
  await expect(page.getByRole('heading', { name: 'Подходящих данных нет' })).toBeVisible();
  await expect(page.getByLabel('Фактический итог свода')).toHaveText('0:00');
});
test('фильтр тарифа сохраняет базу процентов и приведённые часы', async ({ page }) => {
  await search(page, 'E2E-023');
  await expect(page.getByLabel('Приведённый итог свода')).toHaveText('1,083333');
  await page.getByRole('button', { name: 'Направления и тариф' }).click();
  await page.getByRole('button', { name: 'Тариф', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: 'Тариф', exact: true });
  await dialog.getByRole('button').filter({ hasText: 'OVERTIME' }).click();
  await expect(page.getByLabel('Приведённый итог свода')).toHaveText('0,75');
  await expect(
    page.getByLabel('Свод E2E-023').getByText('1,083333 приведённых ч', { exact: true }),
  ).toBeVisible();
  await expect(page.getByLabel('Свод E2E-023').getByText('69,23 %', { exact: true })).toBeVisible();
});
test('диапазон дат, пустой табель, закрытые и смешанные источники', async ({ page }) => {
  await search(page, 'E2E-001');
  await expect(page.getByRole('heading', { name: 'За выбранные даты записей нет' })).toBeVisible();
  await page.getByLabel('Начало периода').fill('2026-08-01');
  await page.getByLabel('Конец периода').fill('2026-08-31');
  await expect(page.getByText('Снимки закрытых месяцев', { exact: true })).toBeVisible();
  await expect(page.getByLabel('Фактический итог свода')).toHaveText('2:00');
  await page.getByLabel('Конец периода').fill('2026-11-30');
  await expect(
    page.getByText('Источник: снимки закрытых месяцев и текущие записи открытых месяцев'),
  ).toBeVisible();
  await page.getByLabel('Начало периода').fill('2026-12-01');
  await expect(
    page.getByRole('region', { name: 'Параметры свода' }).getByRole('alert'),
  ).toContainText('начало не позже окончания');
  await expect(page.getByRole('button', { name: 'Скачать свод XLSX' })).toBeDisabled();
});
test('скачивание настоящего XLSX: свод и комплект табель/свод', async ({ page }, info) => {
  for (const kind of ['summary', 'bundle']) {
    if (kind === 'bundle') {
      await page.getByRole('link', { name: 'Табель по дням' }).click();
      await expect(
        page.getByRole('heading', { name: 'Месячный отчёт', exact: true }),
      ).toBeVisible();
      await page.getByLabel('Отчётный месяц').fill('2026-11');
    }
    const button = page.getByRole('button', {
      name: kind === 'summary' ? 'Скачать свод XLSX' : 'Табель и свод XLSX',
    });
    await expect(button).toBeEnabled();
    const responsePromise = page.waitForResponse(
      (response) =>
        response.url().endsWith('/api/v1/reports/export-xlsx/') &&
        response.request().method() === 'POST',
    );
    const downloadPromise = page.waitForEvent('download');
    await button.click();
    const [response, download] = await Promise.all([responsePromise, downloadPromise]);
    expect(response.status()).toBe(200);
    expect(response.headers()['content-type']).toContain('spreadsheetml.sheet');
    expect(download.suggestedFilename()).toBe(`cp-time_${kind}_2026-11-01_2026-11-30.xlsx`);
    const path = info.outputPath(`${kind}.xlsx`);
    await download.saveAs(path);
    const data = await readFile(path);
    expect(data.subarray(0, 2).toString()).toBe('PK');
    expect(createHash('sha256').update(data).digest('hex')).toBe(
      response.headers()['x-file-sha256'],
    );
    expect(response.request().postDataJSON().page).toBeUndefined();
    await expect(page.getByText('Файл XLSX сформирован', { exact: true }).last()).toBeVisible();
  }
});
test('сбой выгрузки, восстановление и офлайн', async ({ page }) => {
  const button = page.getByRole('button', { name: 'Скачать свод XLSX' });
  await page.route('**/api/v1/reports/export-xlsx/', (route) => route.abort('failed'));
  await button.click();
  await expect(page.locator('.report-export').getByRole('alert')).toContainText(
    'Нет связи с сервером',
  );
  await expect(button).toBeEnabled();
  await page.unroute('**/api/v1/reports/export-xlsx/');
  await page.context().setOffline(true);
  await expect(button).toBeDisabled();
  await page.context().setOffline(false);
  const download = page.waitForEvent('download');
  await button.click();
  await download;
  await expect(page.locator('.report-export').getByRole('alert')).toHaveCount(0);
});
for (const theme of ['light', 'dark'] as const)
  for (const width of [1280, 1440, 1920, 360, 390, 430]) {
    test(`свод ${theme} ${width}: адаптивность, темы и доступность`, async ({ page }) => {
      const errors: string[] = [];
      page.on('pageerror', (error) => errors.push(error.message));
      await page.setViewportSize({ width, height: width < 600 ? 844 : 900 });
      await page.emulateMedia({ colorScheme: theme, reducedMotion: 'reduce' });
      await page.addInitScript((value) => localStorage.setItem('cp-time.theme', value), theme);
      await page.reload();
      await search(page, 'E2E-023');
      await expect(page.getByLabel('Свод E2E-023')).toBeVisible();
      await page.getByRole('combobox', { name: 'Группировка свода' }).click();
      await page
        .getByRole('option', { name: 'Сервис, концедент и вид работ', exact: true })
        .click();
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
        true,
      );
      expect(
        (await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze())
          .violations,
      ).toEqual([]);
      if (width < 600) {
        const scroller = page.getByRole('region', { name: 'Направления E2E-023', exact: true });
        expect(await scroller.evaluate((node) => node.scrollWidth > node.clientWidth)).toBe(true);
      }
      await page.screenshot({
        path: `docs/screenshots/summary-${theme}-${width}.png`,
        fullPage: true,
      });
      expect(errors).toEqual([]);
    });
  }
