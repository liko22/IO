// @vitest-environment jsdom
import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeAll, beforeEach, expect, it } from 'vitest';

import { initI18n } from '../../i18n';
import { apiError, fakeEngine, json, pendingLogin, renderAt } from '../../testing/fakeEngine';
import { useSession } from './session';
import { groupKey, svgDataUrl } from './TotpSteps';

const KEY = 'JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP';
const SETUP = {
  // Shaped like segno's svg_inline output: no xmlns, no size.
  qr_svg: '<svg viewBox="0 0 37 37" class="segno"><path stroke="#000" d="M4 4.5h7"/></svg>',
  manual_key: KEY,
  uri: `otpauth://totp/RW%20Pseudonimizator:jan?secret=${KEY}&issuer=RW%20Pseudonimizator`,
};
const CODES = Array.from({ length: 10 }, (_, i) => `ABCD-EFGH-JK${String(i).padStart(2, '0')}`);

beforeAll(async () => {
  await initI18n();
});

beforeEach(() => {
  useSession.setState({ session: null });
});

it('turns inline SVG into a standalone data-URL image (adds the missing namespace once)', () => {
  const decode = (url: string): string =>
    decodeURIComponent(url.replace('data:image/svg+xml;charset=utf-8,', ''));
  expect(decode(svgDataUrl(SETUP.qr_svg))).toBe(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 37 37" class="segno"><path stroke="#000" d="M4 4.5h7"/></svg>',
  );
  const withNs = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"></svg>';
  expect(decode(svgDataUrl(withNs))).toBe(withNs);
});

it('groups the manual key in blocks of four', () => {
  expect(groupKey(KEY)).toBe('JBSW Y3DP EHPK 3PXP JBSW Y3DP EHPK 3PXP');
  expect(groupKey('ABCDEF')).toBe('ABCD EF');
});

it('setup: QR image, grouped key with copy, one setup request; a wrong code stays on the field', async () => {
  const engine = fakeEngine({
    'POST /auth/totp/setup': () => json(SETUP),
    'POST /auth/totp/confirm': () => apiError(400, 'TOTP_INVALID'),
  });
  pendingLogin('TOTP_SETUP', 'ADMIN');
  await renderAt('/login/totp-setup');

  const qr = await screen.findByRole('img', { name: /Kod QR z kluczem/ });
  expect(qr.getAttribute('src')).toBe(svgDataUrl(SETUP.qr_svg));
  expect(screen.getByLabelText('Klucz do wpisania ręcznie')).toHaveTextContent(groupKey(KEY));
  await userEvent.click(screen.getByRole('button', { name: 'Kopiuj klucz' }));
  expect(engine.bridge.writeText).toHaveBeenCalledWith({ text: KEY });
  expect(await screen.findByRole('status')).toHaveTextContent('Skopiowano do schowka.');

  const code = screen.getByLabelText('Kod z aplikacji');
  expect(code).toHaveAttribute('inputmode', 'numeric');
  expect(code).toHaveAttribute('autocomplete', 'one-time-code');
  expect(code).toHaveAttribute('maxlength', '6');
  await userEvent.type(code, '12 3a456');
  expect(code).toHaveValue('123456');
  await userEvent.click(screen.getByRole('button', { name: 'Potwierdź' }));
  expect(await screen.findByLabelText('Kod z aplikacji')).toHaveAccessibleDescription(
    /Nieprawidłowy kod/,
  );
  expect(engine.requests.filter((r) => r.path === '/auth/totp/setup')).toHaveLength(1);
  expect(engine.requests.find((r) => r.path === '/auth/totp/confirm')?.body).toEqual({
    code: '123456',
  });
});

it('setup: after confirming, recovery codes must be acknowledged before the app opens', async () => {
  const engine = fakeEngine({
    'POST /auth/totp/setup': () => json(SETUP),
    'POST /auth/totp/confirm': () => json({ recovery_codes: CODES }),
  });
  engine.bridge.saveText.mockResolvedValue({ path: 'C:\\Dane\\kody.txt' });
  pendingLogin('TOTP_SETUP', 'ADMIN');
  const router = await renderAt('/login/totp-setup');
  await userEvent.type(await screen.findByLabelText('Kod z aplikacji'), '123456');
  await userEvent.click(screen.getByRole('button', { name: 'Potwierdź' }));

  const list = await screen.findByRole('list', { name: 'Kody zapasowe' });
  expect(
    within(list)
      .getAllByRole('listitem')
      .map((li) => li.textContent),
  ).toEqual(CODES);

  await userEvent.click(screen.getByRole('button', { name: 'Zapisz do pliku…' }));
  expect(engine.bridge.saveText).toHaveBeenCalledWith({
    kind: 'recoveryCodes',
    title: 'Zapisz kody zapasowe',
    filterName: 'Plik tekstowy',
    defaultName: 'rw-pseudonimizator-kody-zapasowe.txt',
    content: `RW Pseudonimizator: kody zapasowe konta jan. Każdy kod działa tylko raz.\n\n${CODES.join('\n')}\n`,
  });
  expect(await screen.findByRole('status')).toHaveTextContent('Zapisano plik: C:\\Dane\\kody.txt');

  const next = screen.getByRole('button', { name: 'Dalej' });
  expect(next).toBeDisabled();
  expect(useSession.getState().session?.stage).toBe('PASSWORD_OK');
  await userEvent.click(
    screen.getByRole('checkbox', { name: 'Zapisałem kody w bezpiecznym miejscu' }),
  );
  await userEvent.click(next);
  expect(await screen.findByRole('heading', { name: 'Import / Zadania' })).toBeVisible();
  expect(router.state.location.pathname).toBe('/jobs');
  expect(useSession.getState().session?.stage).toBe('FULL');
});

it('verify: a code logs in; the recovery toggle swaps the field and sends recovery_code', async () => {
  const engine = fakeEngine({
    'POST /auth/totp/verify': ({ body }) =>
      'recovery_code' in (body as object)
        ? apiError(400, 'RECOVERY_CODE_INVALID')
        : json({ recovery_codes_left: 9 }),
  });
  pendingLogin('TOTP_VERIFY');
  const router = await renderAt('/login/totp-verify');

  const toggle = await screen.findByRole('button', { name: 'Użyj kodu zapasowego' });
  expect(toggle).toHaveAttribute('aria-pressed', 'false');
  await userEvent.click(toggle);
  expect(toggle).toHaveAttribute('aria-pressed', 'true');
  await userEvent.type(screen.getByLabelText('Kod zapasowy'), 'abcd-efgh-jk00');
  await userEvent.click(screen.getByRole('button', { name: 'Zaloguj się' }));
  expect(await screen.findByLabelText('Kod zapasowy')).toHaveAccessibleDescription(
    /Nieprawidłowy albo już wykorzystany kod zapasowy/,
  );
  expect(engine.requests.at(-1)?.body).toEqual({ recovery_code: 'abcd-efgh-jk00' });

  await userEvent.click(toggle);
  await userEvent.type(screen.getByLabelText('Kod z aplikacji'), '654321');
  await userEvent.click(screen.getByRole('button', { name: 'Zaloguj się' }));
  expect(await screen.findByRole('heading', { name: 'Import / Zadania' })).toBeVisible();
  expect(router.state.location.pathname).toBe('/jobs');
  // The jobs screen now loads its own data immediately after successful verification.
  const attempts = engine.requests.filter(
    (request) => request.method === 'POST' && request.path === '/auth/totp/verify',
  );
  expect(attempts.map((request) => request.body)).toEqual([
    { recovery_code: 'abcd-efgh-jk00' },
    { code: '654321' },
  ]);
});

it('verify: few recovery codes left → a warning first, in correct Polish', async () => {
  fakeEngine({ 'POST /auth/totp/verify': () => json({ recovery_codes_left: 2 }) });
  pendingLogin('TOTP_VERIFY');
  await renderAt('/login/totp-verify');
  await userEvent.type(await screen.findByLabelText('Kod z aplikacji'), '654321');
  await userEvent.click(screen.getByRole('button', { name: 'Zaloguj się' }));
  expect(await screen.findByRole('status')).toHaveTextContent('Zostały Ci tylko 2 kody zapasowe.');
  expect(useSession.getState().session?.stage).toBe('PASSWORD_OK');
  await userEvent.click(screen.getByRole('button', { name: 'Dalej' }));
  expect(await screen.findByRole('heading', { name: 'Import / Zadania' })).toBeVisible();
});

it('verify: a lockout is shown above the form with the remaining time', async () => {
  fakeEngine({
    'POST /auth/totp/verify': () => apiError(423, 'AUTH_LOCKED', { retry_after_s: 60 }),
  });
  pendingLogin('TOTP_VERIFY');
  await renderAt('/login/totp-verify');
  await userEvent.type(await screen.findByLabelText('Kod z aplikacji'), '000000');
  await userEvent.click(screen.getByRole('button', { name: 'Zaloguj się' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('Spróbuj ponownie za 1 min.');
  expect(screen.getByLabelText('Kod z aplikacji')).not.toHaveAttribute('aria-invalid');
});
