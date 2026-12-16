/**
 * E3.6 + E4.4 end to end on the real engine (isolated data dir, injected keys): first run, TOTP
 * enrollment with codes computed from the manual key, recovery codes saved through the native
 * dialog, nav by keyboard, creating an OPERATOR, the OPERATOR's first login, and a TOTP login.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { expect, test, type Page } from '@playwright/test';
import * as OTPAuth from 'otpauth';

import { launchApp } from './launch';

const ADMIN = { login: 'admin', name: 'Anna Admin', password: 'Bardzo-dlugie-haslo-1' };
const OPERATOR = {
  login: 'olek',
  name: 'Olek Operator',
  temp: 'Tymczasowe-haslo-olka-1',
  password: 'Wlasne-haslo-olka-2',
};

/** The current code for a manual key, or the one `offsetS` seconds from now. */
function totpCode(manualKey: string, offsetS = 0): string {
  const totp = new OTPAuth.TOTP({
    secret: OTPAuth.Secret.fromBase32(manualKey.replace(/\s/g, '')),
    algorithm: 'SHA1',
    digits: 6,
    period: 30,
  });
  return totp.generate({ timestamp: Date.now() + offsetS * 1000 });
}

async function heading(page: Page, name: string): Promise<void> {
  await expect(page.getByRole('heading', { level: 1, name })).toBeVisible({ timeout: 60_000 });
}

/** Enrollment screen → returns the manual key, ends on the app's start page. */
async function enrollTotp(page: Page): Promise<string> {
  await heading(page, 'Konfiguracja weryfikacji dwuetapowej');
  // The QR is a data: URL image; it must actually load under the production CSP. It has only a
  // viewBox (no intrinsic size, so naturalWidth is 0); decode() rejects if loading was blocked.
  const qr = page.getByRole('img', { name: /Kod QR z kluczem/ });
  await expect(qr).toBeVisible();
  const decoded = await qr.evaluate((img) =>
    (img as unknown as { decode(): Promise<void> }).decode().then(
      () => true,
      () => false,
    ),
  );
  expect(decoded).toBe(true);
  const key = (await page.getByLabel('Klucz do wpisania ręcznie').textContent()) ?? '';
  expect(key).toMatch(/^([A-Z2-7]{4} )+[A-Z2-7]{1,4}$/);
  await page.getByLabel('Kod z aplikacji').fill(totpCode(key));
  await page.getByRole('button', { name: 'Potwierdź' }).click();
  await heading(page, 'Kody zapasowe');
  return key;
}

async function finishRecovery(page: Page): Promise<void> {
  const next = page.getByRole('button', { name: 'Dalej' });
  await expect(next).toBeDisabled();
  await page.getByRole('checkbox', { name: 'Zapisałem kody w bezpiecznym miejscu' }).check();
  await next.click();
  await heading(page, 'Import / Zadania');
}

async function login(page: Page, user: string, password: string): Promise<void> {
  await heading(page, 'Logowanie');
  await page.getByLabel('Login').fill(user);
  await page.getByLabel('Hasło', { exact: true }).fill(password);
  await page.getByRole('button', { name: 'Zaloguj się' }).click();
}

test('first run → admin with TOTP → creates an OPERATOR → OPERATOR first login → admin TOTP login', async () => {
  test.setTimeout(180_000);
  const { app, cleanup } = await launchApp();
  try {
    const page = await app.firstWindow();
    const savedFile = join(
      await app.evaluate(({ app: electronApp }) => electronApp.getPath('temp')),
      `rw-e2e-kody-${String(Date.now())}.txt`,
    );

    // 1. First run: create the admin, then enroll TOTP.
    await heading(page, 'Utwórz konto administratora');
    await page.getByLabel('Login').fill(ADMIN.login);
    await page.getByLabel('Imię i nazwisko').fill(ADMIN.name);
    await page.getByLabel('Hasło', { exact: true }).fill(ADMIN.password);
    await page.getByLabel('Powtórz hasło').fill(ADMIN.password);
    await page.getByRole('button', { name: 'Utwórz konto' }).click();
    const adminKey = await enrollTotp(page);

    // Recovery codes: 10 of them, saved through the native dialog (stubbed in main) and copied.
    const codes = await page
      .getByRole('list', { name: 'Kody zapasowe' })
      .getByRole('listitem')
      .allTextContents();
    expect(codes).toHaveLength(10);
    await app.evaluate(({ dialog }, filePath) => {
      dialog.showSaveDialog = () => Promise.resolve({ canceled: false, filePath });
    }, savedFile);
    await page.getByRole('button', { name: 'Zapisz do pliku…' }).click();
    await expect(page.getByRole('status')).toContainText('Zapisano plik:');
    const saved = readFileSync(savedFile, 'utf8');
    for (const code of codes) expect(saved).toContain(code);
    await page.getByRole('button', { name: 'Kopiuj kody' }).click();
    await expect(page.getByRole('status')).toHaveText('Skopiowano do schowka.');
    expect(await app.evaluate(({ clipboard }) => clipboard.readText())).toContain(codes[0]);
    await app.evaluate(({ clipboard }) => {
      clipboard.clear();
    });
    await finishRecovery(page);

    // 2. Navigation by keyboard, in order (moved here from E1.2).
    // Start from "nothing focused", like a freshly opened page.
    await page.evaluate(() => {
      const doc = (
        globalThis as unknown as { document: { activeElement: { blur(): void } | null } }
      ).document;
      doc.activeElement?.blur();
    });
    const order: [role: 'link' | 'button', name: string][] = [
      ['link', 'Przejdź do treści'],
      ['link', 'Import / Zadania'],
      ['link', 'Reporterzy'],
      ['link', 'Użytkownicy'],
      ['link', 'Moje konto'],
      ['button', 'Wyloguj'],
    ];
    for (const [role, name] of order) {
      await page.keyboard.press('Tab');
      await expect(page.getByRole(role, { name, exact: true })).toBeFocused();
    }

    // 3. Create an OPERATOR.
    await page.getByRole('link', { name: 'Użytkownicy' }).click();
    await heading(page, 'Użytkownicy');
    await page.getByRole('button', { name: 'Dodaj użytkownika' }).click();
    const dialog = page.getByRole('dialog', { name: 'Nowy użytkownik' });
    await dialog.getByLabel('Login').fill(OPERATOR.login);
    await dialog.getByLabel('Imię i nazwisko').fill(OPERATOR.name);
    await dialog.getByRole('radio', { name: 'Operator' }).check();
    await dialog.getByLabel('Hasło tymczasowe').fill(OPERATOR.temp);
    await dialog.getByRole('button', { name: 'Utwórz konto' }).click();
    await expect(page.getByRole('status')).toContainText('Utworzono konto olek.');
    await expect(page.getByRole('row', { name: /olek/ })).toContainText('wymaga zmiany hasła');

    // 4. Log out; the OPERATOR's first login: change password → TOTP → no "Użytkownicy".
    await page.getByRole('button', { name: 'Wyloguj' }).click();
    await login(page, OPERATOR.login, OPERATOR.temp);
    await heading(page, 'Zmień hasło tymczasowe');
    await page.getByLabel('Hasło tymczasowe').fill(OPERATOR.temp);
    await page.getByLabel('Nowe hasło', { exact: true }).fill(OPERATOR.password);
    await page.getByLabel('Powtórz nowe hasło').fill(OPERATOR.password);
    await page.getByRole('button', { name: 'Zmień hasło' }).click();
    await enrollTotp(page);
    await finishRecovery(page);
    await expect(page.getByText('Zalogowano: Olek Operator (Operator)')).toBeVisible();
    const nav = page.getByRole('navigation', { name: 'Nawigacja główna' });
    await expect(nav.getByRole('link', { name: 'Moje konto' })).toBeVisible();
    await expect(nav.getByRole('link', { name: 'Użytkownicy' })).toHaveCount(0);

    // 5. The admin logs in again with a TOTP code (E4.3/E4.4 verify screen). The enrollment
    // code's time step is used up, so take the next step's code (inside the ±1 window).
    await page.getByRole('button', { name: 'Wyloguj' }).click();
    await login(page, ADMIN.login, ADMIN.password);
    await heading(page, 'Weryfikacja dwuetapowa');
    await page.getByLabel('Kod z aplikacji').fill(totpCode(adminKey, 30));
    await page.getByRole('button', { name: 'Zaloguj się' }).click();
    await heading(page, 'Import / Zadania');
    await page.getByRole('link', { name: 'Użytkownicy' }).click();
    await expect(page.getByRole('row', { name: /olek/ })).toContainText(
      'weryfikacja dwuetapowa włączona',
    );
  } finally {
    await app.close();
    cleanup();
  }
});
