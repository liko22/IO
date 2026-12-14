import { _electron as electron, expect, test } from '@playwright/test';

test('app starts hardened, in Polish, with the placeholder page', async () => {
  const app = await electron.launch({ args: ['.'] });
  try {
    const page = await app.firstWindow();
    await expect(page.locator('html')).toHaveAttribute('lang', 'pl');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('RW Anonimizator');
    await expect(page.getByText(/^Wersja \d+\.\d+\.\d+$/)).toBeVisible();

    // Renderer has no Node.js, and the preload bridge exposes only the typed API.
    const surface = await page.evaluate(() => ({
      require: typeof (globalThis as { require?: unknown }).require,
      process: typeof (globalThis as { process?: unknown }).process,
      rwKeys: Object.keys((globalThis as unknown as { rw: object }).rw),
    }));
    expect(surface).toEqual({ require: 'undefined', process: 'undefined', rwKeys: ['appInfo'] });

    // Production build carries the strict CSP.
    const csp = await page
      .locator('meta[http-equiv="Content-Security-Policy"]')
      .getAttribute('content');
    expect(csp).toContain("script-src 'self'");
  } finally {
    await app.close();
  }
});
