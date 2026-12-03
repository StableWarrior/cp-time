import { test, expect, type BrowserContext, type Page } from '@playwright/test';
import { createHash } from 'node:crypto';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { join } from 'node:path';

let cookies: Awaited<ReturnType<BrowserContext['cookies']>>;
test.beforeAll(async ({ browser }, info) => {
  const file = join(info.project.outputDir, 'one-c-session.json');
  try {
    cookies = JSON.parse(await readFile(file, 'utf8'));
    return;
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== 'ENOENT') throw error;
  }
  const context = await browser.newContext({ baseURL: 'http://127.0.0.1:3000' });
  const csrf = (await (await context.request.get('/api/v1/auth/csrf/')).json()).csrf_token;
  const response = await context.request.post('/api/v1/auth/login/', {
    headers: { 'X-CSRFToken': csrf, Origin: 'http://127.0.0.1:3000' },
    data: { username: 'e2e_manager', password: 'CpTime-browser-test-only-7!passphrase' },
  });
  expect(response.status()).toBe(200);
  cookies = await context.cookies();
  await mkdir(info.project.outputDir, { recursive: true });
  await writeFile(file, JSON.stringify(cookies), { mode: 0o600 });
  await context.close();
});
test.beforeEach(async ({ page }) => {
  await page.context().addCookies(cookies);
  await page.goto('/management/reports/monthly');
  await page.getByLabel('Отчётный месяц').fill('2026-11');
  await expect(page.getByRole('button', { name: 'Для 1С XLSX', exact: true })).toBeEnabled();
});
async function download(page: Page) {
  const response = page.waitForResponse(
    (r) => r.url().endsWith('/api/v1/reports/export-xlsx/') && r.request().method() === 'POST',
  );
  const file = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Для 1С XLSX', exact: true }).click();
  return Promise.all([response, file]);
}
test('1С: настоящее скачивание, кириллическое имя и выбранные фильтры', async ({ page }, info) => {
  await page.getByLabel('Сотрудник', { exact: true }).fill('E2E-023');
  await expect(page.getByText('1–1 из 1')).toBeVisible();
  await page.getByRole('button', { name: 'Направления и тариф' }).click();
  await page.getByRole('button', { name: 'Тариф', exact: true }).click();
  await page
    .getByRole('dialog', { name: 'Тариф', exact: true })
    .getByRole('button')
    .filter({ hasText: 'OVERTIME' })
    .click();
  await expect(page.getByRole('button', { name: 'Для 1С XLSX', exact: true })).toBeEnabled();
  const [response, file] = await download(page);
  expect(response.status()).toBe(200);
  expect(file.suggestedFilename()).toBe('для 1С (предварительно).xlsx');
  const body = response.request().postDataJSON();
  expect(body.kind).toBe('one_c');
  expect(body.month).toBe('2026-11-01');
  expect(body.search).toBe('E2E-023');
  expect(body.rate_type_id).toBeGreaterThan(0);
  expect(body.page).toBeUndefined();
  expect(body.page_size).toBeUndefined();
  const path = info.outputPath('one-c.xlsx');
  await file.saveAs(path);
  const bytes = await readFile(path);
  expect(bytes.subarray(0, 2).toString()).toBe('PK');
  expect(createHash('sha256').update(bytes).digest('hex')).toBe(
    response.headers()['x-file-sha256'],
  );
});
test('1С: закрытый месяц скачивается как окончательный файл', async ({ page }) => {
  await page.getByLabel('Отчётный месяц').fill('2026-08');
  await expect(page.getByText('Снимок закрытого месяца', { exact: true })).toBeVisible();
  const [response, file] = await download(page);
  expect(response.status()).toBe(200);
  expect(file.suggestedFilename()).toBe('для 1С.xlsx');
  expect(response.request().postDataJSON().month).toBe('2026-08-01');
});
test('1С: ошибка загрузки и offline не мешают восстановить скачивание', async ({ page }) => {
  const button = page.getByRole('button', { name: 'Для 1С XLSX', exact: true });
  await page.route('**/api/v1/reports/export-xlsx/', (route) => route.abort('failed'));
  await button.click();
  const section = page.locator('.report-export').filter({ has: button });
  await expect(section.getByRole('alert')).toContainText('Нет связи с сервером');
  await page.unroute('**/api/v1/reports/export-xlsx/');
  await page.context().setOffline(true);
  await expect(button).toBeDisabled();
  await page.context().setOffline(false);
  const [response] = await download(page);
  expect(response.status()).toBe(200);
  await expect(section.getByRole('alert')).toHaveCount(0);
});
