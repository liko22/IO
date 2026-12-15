// @vitest-environment jsdom
import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { createMemoryRouter } from 'react-router';
import { beforeAll, beforeEach, expect, it, vi } from 'vitest';

import type { EngineStatus } from '../../shared/ipc';
import { useSession, type Role } from '../features/auth/session';
import { initI18n } from '../i18n';
import { App } from './App';
import { routes } from './routes';

const READY: EngineStatus = {
  state: 'ready',
  baseUrl: 'http://127.0.0.1:5555',
  token: 't'.repeat(43),
  pid: 42,
};
const fetchMock = vi.fn<typeof fetch>();

beforeAll(async () => {
  await initI18n();
});

beforeEach(() => {
  useSession.setState({ session: null });
  fetchMock.mockReset();
  fetchMock.mockImplementation(() =>
    Promise.resolve(
      new Response(JSON.stringify({ status: 'ok', version: '0.1.0' }), { status: 200 }),
    ),
  );
  vi.stubGlobal('fetch', fetchMock);
  Object.defineProperty(window, 'rw', {
    configurable: true,
    value: {
      appInfo: vi.fn().mockResolvedValue({ version: '1.2.3', platform: 'win32' }),
      engine: {
        status: vi.fn().mockResolvedValue(READY),
        onStatus: () => () => undefined,
        retry: vi.fn(),
      },
    },
  });
});

function login(role: Role): void {
  useSession.setState({
    session: { token: 's'.repeat(43), user: { login: 'jan', displayName: 'Jan Nowak', role } },
  });
}

async function renderAt(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(<App router={router} />);
  await screen.findByRole('main');
  return router;
}

it('logged out: any route lands on the login placeholder, with no navigation', async () => {
  const router = await renderAt('/reporters');
  expect(await screen.findByRole('heading', { level: 1, name: 'Logowanie' })).toBeInTheDocument();
  expect(router.state.location.pathname).toBe('/login');
  expect(screen.queryByRole('navigation')).not.toBeInTheDocument();
  expect(await screen.findByText('Silnik przetwarzania działa (wersja 0.1.0).')).toBeVisible();
});

it('OPERATOR: no "Użytkownicy" link, and the route shows "Brak uprawnień"', async () => {
  login('OPERATOR');
  await renderAt('/users');
  expect(await screen.findByRole('heading', { name: 'Brak uprawnień' })).toBeInTheDocument();
  const nav = screen.getByRole('navigation', { name: 'Nawigacja główna' });
  expect(within(nav).queryByRole('link', { name: 'Użytkownicy' })).not.toBeInTheDocument();
  expect(screen.getByText('Zalogowano: Jan Nowak (Operator)')).toBeInTheDocument();
});

it('ADMIN: sees "Użytkownicy", and the active link is marked as the current page', async () => {
  login('ADMIN');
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
  login('ADMIN');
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

it('Wyloguj clears the session and returns to login', async () => {
  login('EDITOR');
  const router = await renderAt('/account');
  await userEvent.click(await screen.findByRole('button', { name: 'Wyloguj' }));
  expect(await screen.findByRole('heading', { name: 'Logowanie' })).toBeInTheDocument();
  expect(useSession.getState().session).toBeNull();
  expect(router.state.location.pathname).toBe('/login');
});

it('losing the session on a protected page (e.g. after a 401) sends the user to login', async () => {
  login('EDITOR');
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
