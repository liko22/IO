// @vitest-environment jsdom
import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeAll, beforeEach, expect, it } from 'vitest';

import { initI18n } from '../../i18n';
import { apiError, fakeEngine, json, pendingLogin, renderAt, USER } from '../../testing/fakeEngine';
import { useSession } from './session';

const LOGIN_OK = {
  token: 'x'.repeat(43),
  next: 'CHANGE_PASSWORD',
  user: { id: USER.id, login: USER.login, display_name: USER.displayName, role: 'OPERATOR' },
};

beforeAll(async () => {
  await initI18n();
});

beforeEach(() => {
  useSession.setState({ session: null });
});

async function fillLogin(login: string, password: string): Promise<void> {
  await userEvent.type(await screen.findByLabelText('Login'), login);
  await userEvent.type(screen.getByLabelText('Hasło'), password);
  await userEvent.click(screen.getByRole('button', { name: 'Zaloguj się' }));
}

it('login: wrong credentials show the generic message and clear the password', async () => {
  fakeEngine({ 'POST /auth/login': () => apiError(401, 'AUTH_INVALID_CREDENTIALS') });
  await renderAt('/login');
  await fillLogin('jan', 'zle-haslo-123');
  expect(await screen.findByRole('alert')).toHaveTextContent('Nieprawidłowy login lub hasło.');
  expect(screen.getByLabelText('Hasło')).toHaveValue('');
  expect(useSession.getState().session).toBeNull();
});

it('login: a locked account shows the remaining time', async () => {
  fakeEngine({ 'POST /auth/login': () => apiError(423, 'AUTH_LOCKED', { retry_after_s: 90 }) });
  await renderAt('/login');
  await fillLogin('jan', 'cokolwiek-123');
  expect(await screen.findByRole('alert')).toHaveTextContent('Spróbuj ponownie za 1 min 30 s.');
});

it('login: success stores a PASSWORD_OK session and goes to the pending step', async () => {
  const engine = fakeEngine({ 'POST /auth/login': () => json(LOGIN_OK) });
  const router = await renderAt('/login');
  await fillLogin('jan', 'Haslo-tymczasowe-1');
  expect(await screen.findByRole('heading', { name: 'Zmień hasło tymczasowe' })).toBeVisible();
  expect(router.state.location.pathname).toBe('/login/password');
  expect(useSession.getState().session).toMatchObject({
    token: LOGIN_OK.token,
    stage: 'PASSWORD_OK',
    next: 'CHANGE_PASSWORD',
    user: { id: 7, login: 'jan', displayName: 'Jan Nowak', role: 'OPERATOR' },
  });
  expect(engine.requests.find((r) => r.path === '/auth/login')?.body).toEqual({
    login: 'jan',
    password: 'Haslo-tymczasowe-1',
  });
});

it('setup: engine field errors appear on their fields, tied with aria-describedby', async () => {
  fakeEngine({
    'GET /setup/status': () => json({ needs_admin: true }),
    'POST /setup/admin': () =>
      apiError(422, 'VALIDATION_FAILED', {
        errors: [
          { field: 'login', code: 'LOGIN_INVALID', params: { min_length: 3, max_length: 64 } },
          { field: 'password', code: 'PASSWORD_TOO_COMMON', params: {} },
        ],
      }),
  });
  await renderAt('/setup');
  await userEvent.type(await screen.findByLabelText('Login'), 'Ąd');
  await userEvent.type(screen.getByLabelText('Imię i nazwisko'), 'Anna Admin');
  await userEvent.type(screen.getByLabelText('Hasło'), 'password1234');
  await userEvent.type(screen.getByLabelText('Powtórz hasło'), 'password1234');
  await userEvent.click(screen.getByRole('button', { name: 'Utwórz konto' }));

  expect(await screen.findByRole('alert')).toHaveTextContent('Formularz zawiera błędy');
  const login = screen.getByLabelText('Login');
  expect(login).toHaveAttribute('aria-invalid', 'true');
  expect(login).toHaveAccessibleDescription(/od 3 do 64 znaków/);
  expect(screen.getByLabelText('Hasło')).toHaveAccessibleDescription(/zbyt popularne/);
  expect(screen.getByLabelText('Imię i nazwisko')).not.toHaveAttribute('aria-invalid');
});

it('setup: mismatched passwords are caught before anything is sent', async () => {
  const engine = fakeEngine({ 'GET /setup/status': () => json({ needs_admin: true }) });
  await renderAt('/setup');
  await userEvent.type(await screen.findByLabelText('Login'), 'admin');
  await userEvent.type(screen.getByLabelText('Imię i nazwisko'), 'Anna Admin');
  await userEvent.type(screen.getByLabelText('Hasło'), 'Dlugie-haslo-123');
  await userEvent.type(screen.getByLabelText('Powtórz hasło'), 'Dlugie-haslo-124');
  await userEvent.click(screen.getByRole('button', { name: 'Utwórz konto' }));
  expect(screen.getByLabelText('Powtórz hasło')).toHaveAccessibleDescription(
    'Hasła nie są takie same.',
  );
  expect(engine.requests.some((r) => r.path === '/setup/admin')).toBe(false);
});

it('setup: creates the admin, then logs in with the same credentials and goes to TOTP setup', async () => {
  const engine = fakeEngine({
    'GET /setup/status': () => json({ needs_admin: true }),
    'POST /setup/admin': () =>
      json({ id: 1, login: 'admin', display_name: 'Anna Admin', role: 'ADMIN' }, 201),
    'POST /auth/login': () =>
      json({
        ...LOGIN_OK,
        next: 'TOTP_SETUP',
        user: { id: 1, login: 'admin', display_name: 'Anna Admin', role: 'ADMIN' },
      }),
  });
  const router = await renderAt('/setup');
  await userEvent.type(await screen.findByLabelText('Login'), 'admin');
  await userEvent.type(screen.getByLabelText('Imię i nazwisko'), 'Anna Admin');
  await userEvent.type(screen.getByLabelText('Hasło'), 'Dlugie-haslo-123');
  await userEvent.type(screen.getByLabelText('Powtórz hasło'), 'Dlugie-haslo-123');
  await userEvent.click(screen.getByRole('button', { name: 'Utwórz konto' }));
  await screen.findByRole('heading', { name: 'Konfiguracja weryfikacji dwuetapowej' });
  expect(router.state.location.pathname).toBe('/login/totp-setup');
  expect(engine.requests.find((r) => r.path === '/setup/admin')?.body).toEqual({
    login: 'admin',
    display_name: 'Anna Admin',
    password: 'Dlugie-haslo-123',
  });
  expect(engine.requests.find((r) => r.path === '/auth/login')?.body).toEqual({
    login: 'admin',
    password: 'Dlugie-haslo-123',
  });
});

it('forced password change: a wrong temporary password is shown on its field', async () => {
  fakeEngine({
    'POST /auth/password': () =>
      apiError(422, 'VALIDATION_FAILED', {
        errors: [{ field: 'current_password', code: 'CURRENT_PASSWORD_INVALID', params: {} }],
      }),
  });
  pendingLogin('CHANGE_PASSWORD');
  await renderAt('/login/password');
  await userEvent.type(await screen.findByLabelText('Hasło tymczasowe'), 'zle');
  await userEvent.type(screen.getByLabelText('Nowe hasło'), 'Nowe-dlugie-haslo-1');
  await userEvent.type(screen.getByLabelText('Powtórz nowe hasło'), 'Nowe-dlugie-haslo-1');
  await userEvent.click(screen.getByRole('button', { name: 'Zmień hasło' }));
  expect(await screen.findByLabelText('Hasło tymczasowe')).toHaveAccessibleDescription(
    'Obecne hasło jest nieprawidłowe.',
  );
  // A 422, not a 401: the pending session survives.
  expect(useSession.getState().session?.next).toBe('CHANGE_PASSWORD');
});

it('forced password change: success moves on to the step the engine names', async () => {
  fakeEngine({ 'POST /auth/password': () => json({ next: 'TOTP_SETUP' }) });
  pendingLogin('CHANGE_PASSWORD');
  const router = await renderAt('/login/password');
  await userEvent.type(await screen.findByLabelText('Hasło tymczasowe'), 'Tymczasowe-haslo-1');
  await userEvent.type(screen.getByLabelText('Nowe hasło'), 'Nowe-dlugie-haslo-1');
  await userEvent.type(screen.getByLabelText('Powtórz nowe hasło'), 'Nowe-dlugie-haslo-1');
  await userEvent.click(screen.getByRole('button', { name: 'Zmień hasło' }));
  await screen.findByRole('heading', { name: 'Konfiguracja weryfikacji dwuetapowej' });
  expect(router.state.location.pathname).toBe('/login/totp-setup');
});
