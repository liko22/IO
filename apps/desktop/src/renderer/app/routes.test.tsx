// @vitest-environment jsdom
import { act, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeAll, beforeEach, expect, it } from 'vitest';

import { useSession } from '../features/auth/session';
import { initI18n } from '../i18n';
import { fakeEngine, json, loginAs, pendingLogin, renderAt } from '../testing/fakeEngine';

let engine: ReturnType<typeof fakeEngine>;

beforeAll(async () => {
  await initI18n();
});

beforeEach(() => {
  useSession.setState({ session: null });
  engine = fakeEngine();
});

it('logged out: any route lands on the login screen, with no navigation', async () => {
  const router = await renderAt('/reporters');
  expect(await screen.findByRole('heading', { level: 1, name: 'Logowanie' })).toBeInTheDocument();
  expect(router.state.location.pathname).toBe('/login');
  expect(screen.queryByRole('navigation')).not.toBeInTheDocument();
  const footer = screen.getByRole('contentinfo');
  expect(
    await within(footer).findByText('Silnik przetwarzania działa (wersja 0.1.0).'),
  ).toBeVisible();
  expect(await within(footer).findByText('Wersja 1.2.3')).toBeVisible();
});

it('first run (no users yet): the login screen hands over to "Utwórz konto administratora"', async () => {
  engine = fakeEngine({ 'GET /setup/status': () => json({ needs_admin: true }) });
  const router = await renderAt('/');
  expect(
    await screen.findByRole('heading', { level: 1, name: 'Utwórz konto administratora' }),
  ).toBeInTheDocument();
  expect(router.state.location.pathname).toBe('/setup');
});

it('once an admin exists, /setup goes to the login screen', async () => {
  const router = await renderAt('/setup');
  expect(await screen.findByRole('heading', { level: 1, name: 'Logowanie' })).toBeInTheDocument();
  expect(router.state.location.pathname).toBe('/login');
});

it('a login halfway through (PASSWORD_OK) is held at its step, never in the app', async () => {
  pendingLogin('CHANGE_PASSWORD');
  const router = await renderAt('/jobs');
  expect(
    await screen.findByRole('heading', { level: 1, name: 'Zmień hasło tymczasowe' }),
  ).toBeInTheDocument();
  expect(router.state.location.pathname).toBe('/login/password');
  expect(screen.queryByRole('navigation')).not.toBeInTheDocument();
});

it('a step route that is not the pending one redirects to the right step', async () => {
  pendingLogin('TOTP_VERIFY');
  const router = await renderAt('/login/password');
  expect(
    await screen.findByRole('heading', { level: 1, name: 'Weryfikacja dwuetapowa' }),
  ).toBeInTheDocument();
  expect(router.state.location.pathname).toBe('/login/totp-verify');
});

it('"Anuluj logowanie" ends the pending session in the engine and returns to login', async () => {
  pendingLogin('TOTP_SETUP');
  const router = await renderAt('/login/totp-setup');
  await userEvent.click(await screen.findByRole('button', { name: 'Anuluj logowanie' }));
  expect(await screen.findByRole('heading', { name: 'Logowanie' })).toBeInTheDocument();
  expect(router.state.location.pathname).toBe('/login');
  expect(useSession.getState().session).toBeNull();
  expect(engine.requests.some((r) => r.method === 'POST' && r.path === '/auth/logout')).toBe(true);
});

it('OPERATOR: no "Użytkownicy" link, and the route shows "Brak uprawnień"', async () => {
  loginAs('OPERATOR');
  await renderAt('/users');
  expect(await screen.findByRole('heading', { name: 'Brak uprawnień' })).toBeInTheDocument();
  const nav = screen.getByRole('navigation', { name: 'Nawigacja główna' });
  expect(within(nav).queryByRole('link', { name: 'Użytkownicy' })).not.toBeInTheDocument();
  expect(screen.getByText('Zalogowano: Jan Nowak (Operator)')).toBeInTheDocument();
});

it('ADMIN: sees "Użytkownicy", and the active link is marked as the current page', async () => {
  engine = fakeEngine({ 'GET /admin/users': () => json([]) });
  loginAs('ADMIN');
  await renderAt('/users');
  expect(await screen.findByRole('heading', { name: 'Użytkownicy' })).toBeInTheDocument();
  const nav = screen.getByRole('navigation');
  expect(within(nav).getByRole('link', { name: 'Użytkownicy' })).toHaveAttribute(
    'aria-current',
    'page',
  );
  expect(within(nav).getByRole('link', { name: 'Reporterzy' })).not.toHaveAttribute('aria-current');
});

it('Tab order: skip link → nav links → Wyloguj; links navigate; the skip link focuses main', async () => {
  loginAs('ADMIN');
  const router = await renderAt('/');
  expect(await screen.findByRole('heading', { name: 'Import / Zadania' })).toBeInTheDocument();

  const user = userEvent.setup();
  const expected = [
    ['link', 'Przejdź do treści'],
    ['link', 'Import / Zadania'],
    ['link', 'Reporterzy'],
    ['link', 'Użytkownicy'],
    ['link', 'Moje konto'],
    ['button', 'Wyloguj'],
  ] as const;
  for (const [role, name] of expected) {
    await user.tab();
    expect(document.activeElement).toBe(screen.getByRole(role, { name }));
  }

  await user.click(screen.getByRole('link', { name: 'Reporterzy' }));
  expect(await screen.findByRole('heading', { name: 'Reporterzy' })).toBeInTheDocument();
  expect(router.state.location.pathname).toBe('/reporters');

  await user.click(screen.getByRole('link', { name: 'Przejdź do treści' }));
  expect(document.activeElement).toBe(screen.getByRole('main'));
  expect(router.state.location.pathname).toBe('/reporters');
});

it('Wyloguj ends the session in the engine, clears it and returns to login', async () => {
  loginAs('EDITOR');
  const router = await renderAt('/account');
  await userEvent.click(await screen.findByRole('button', { name: 'Wyloguj' }));
  expect(await screen.findByRole('heading', { name: 'Logowanie' })).toBeInTheDocument();
  expect(useSession.getState().session).toBeNull();
  expect(router.state.location.pathname).toBe('/login');
  const logout = engine.requests.find((r) => r.path === '/auth/logout');
  expect(logout?.session).toBe('s'.repeat(43));
});

it('losing the session on a protected page (e.g. after a 401) sends the user to login', async () => {
  loginAs('EDITOR');
  const router = await renderAt('/jobs');
  expect(await screen.findByRole('heading', { name: 'Import / Zadania' })).toBeInTheDocument();
  act(() => {
    useSession.getState().clear();
  });
  expect(await screen.findByRole('heading', { name: 'Logowanie' })).toBeInTheDocument();
  expect(router.state.location.pathname).toBe('/login');
});

it('unknown routes show "Nie znaleziono strony" with a way home', async () => {
  await renderAt('/does-not-exist');
  expect(await screen.findByRole('heading', { name: 'Nie znaleziono strony' })).toBeVisible();
  expect(screen.getByRole('link', { name: 'Wróć do strony głównej' })).toBeInTheDocument();
});
