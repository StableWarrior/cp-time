import { test, expect } from '@playwright/test';

test.use({ baseURL: 'http://localhost:8080' });
test('production: общий origin, реальные assets и закрытый UI Kit', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Вход в CP Time' })).toBeVisible();
  await page.getByRole('button', { name: 'Тема оформления' }).click();
  await page.getByRole('menuitem', { name: 'Тёмная', exact: true }).click();
  await page.goto('/management/login');
  await expect(page.getByRole('heading', { name: 'Вход в CP Time' })).toBeVisible();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  await page.goto('/management/reports/monthly');
  await expect(page).toHaveURL(/\/management\/login$/);
  await expect(page.getByRole('heading', { name: 'Вход в CP Time' })).toBeVisible();
  expect((await page.request.get('/management/ui-kit')).status()).toBe(404);
  expect((await page.request.get('/technical-admin/')).status()).toBe(404);
  expect((await page.request.get('/api/v1/health/ready/')).ok()).toBe(true);
  const manifest = await page.request.get('/manifest.webmanifest');
  const data = await manifest.json();
  expect(data.display).toBe('standalone');
  expect(data.scope).toBe('/');
  for (const icon of data.icons) {
    const asset = await page.request.get(icon.src);
    expect(asset.ok()).toBe(true);
    expect(asset.headers()['content-type']).toContain('image/png');
  }
  const deep = await page.request.get('/timesheet');
  expect(deep.ok()).toBe(true);
  expect(deep.headers()['cache-control']).toContain('no-store');
  expect(errors).toEqual([]);
});
test('production: service worker хранит только публичную offline-страницу', async ({
  page,
  context,
}) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Вход в CP Time' })).toBeVisible();
  await page.evaluate(() => navigator.serviceWorker.ready);
  await page.reload();
  await expect.poll(() => page.evaluate(() => !!navigator.serviceWorker.controller)).toBe(true);
  await page.evaluate(() => fetch('/api/v1/auth/me/', { cache: 'no-store' }));
  const cached = await page.evaluate(async () => {
    const names = await caches.keys();
    const urls: string[] = [];
    for (const name of names) {
      const cache = await caches.open(name);
      urls.push(...(await cache.keys()).map((request) => new URL(request.url).pathname));
    }
    return urls;
  });
  expect(cached).toEqual(['/offline.html']);
  await context.setOffline(true);
  await page.goto('/timesheet');
  await expect(page.getByRole('heading', { name: 'Нет соединения' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Повторить' })).toBeVisible();
  await context.setOffline(false);
  await page.getByRole('button', { name: 'Повторить' }).click();
  await expect(page.getByRole('heading', { name: 'Вход в CP Time' })).toBeVisible();
});
