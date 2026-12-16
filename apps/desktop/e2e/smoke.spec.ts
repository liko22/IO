import { expect, test, type Page } from '@playwright/test';

import { launchApp } from './launch';

interface EngineInfo {
  state: string;
  pid?: number;
}

function isAlive(pid: number): boolean {
  try {
    process.kill(pid, 0);
    return true;
  } catch {
    return false;
  }
}

const engineStatus = (page: Page): Promise<EngineInfo> =>
  page.evaluate(() =>
    (
      globalThis as unknown as { rw: { engine: { status(): Promise<EngineInfo> } } }
    ).rw.engine.status(),
  );

test('app starts hardened, in Polish, talks to the engine, survives an engine crash', async () => {
  const { app, cleanup } = await launchApp();
  let enginePids: number[] = [];
  try {
    const page = await app.firstWindow();
    await expect(page.locator('html')).toHaveAttribute('lang', 'pl');

    // Renderer → engine round trip (production CSP + CORS `Origin: null` + bearer token).
    await expect(page.getByText('Silnik przetwarzania działa (wersja 0.1.0).')).toBeVisible({
      timeout: 60_000,
    });
    await expect(page.getByText(/^Wersja \d+\.\d+\.\d+$/)).toBeVisible();

    // A fresh install (no users) lands on the first-run screen (E3.6); the skip link is first
    // in Tab order.
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Utwórz konto administratora');
    expect(new URL(page.url()).hash).toBe('#/setup');
    await expect(page.getByRole('navigation')).toHaveCount(0);
    await page.keyboard.press('Tab');
    await expect(page.getByRole('link', { name: 'Przejdź do treści' })).toBeFocused();
    await page.keyboard.press('Enter');
    await expect(page.getByRole('main')).toBeFocused();
    expect(new URL(page.url()).hash).toBe('#/setup');

    // Renderer has no Node.js, and the preload bridge exposes only the typed API.
    const surface = await page.evaluate(() => ({
      require: typeof (globalThis as { require?: unknown }).require,
      process: typeof (globalThis as { process?: unknown }).process,
      rwKeys: Object.keys((globalThis as unknown as { rw: object }).rw).sort(),
    }));
    expect(surface).toEqual({
      require: 'undefined',
      process: 'undefined',
      rwKeys: ['appInfo', 'clipboard', 'dialog', 'engine'],
    });

    const csp = await page
      .locator('meta[http-equiv="Content-Security-Policy"]')
      .getAttribute('content');
    expect(csp).toContain("script-src 'self'");

    // Kill the engine like a user would in Task Manager → the app recovers by itself.
    const first = await engineStatus(page);
    expect(first.state).toBe('ready');
    enginePids.push(first.pid ?? 0);
    process.kill(first.pid ?? 0);
    await expect
      .poll(
        async () => {
          const s = await engineStatus(page);
          return s.state === 'ready' && s.pid !== first.pid;
        },
        { timeout: 60_000 },
      )
      .toBe(true);
    await expect(page.getByText('Silnik przetwarzania działa (wersja 0.1.0).')).toBeVisible({
      timeout: 30_000,
    });
    enginePids.push((await engineStatus(page)).pid ?? 0);
  } finally {
    await app.close();
    cleanup();
  }

  // Closing the app must not leave a python.exe behind.
  await expect.poll(() => enginePids.filter(isAlive), { timeout: 10_000 }).toEqual([]);
  enginePids = [];
});
