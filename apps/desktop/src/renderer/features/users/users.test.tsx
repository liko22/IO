// @vitest-environment jsdom
import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeAll, beforeEach, expect, it } from 'vitest';

import { initI18n } from '../../i18n';
import { apiError, fakeEngine, json, loginAs, renderAt } from '../../testing/fakeEngine';
import { useSession } from '../auth/session';

const ADMIN = {
  id: 1,
  login: 'admin',
  display_name: 'Anna Admin',
  role: 'ADMIN',
  is_active: true,
  totp_enabled: true,
  must_change_password: false,
  locked: false,
  created_at: '2026-12-16T09:00:00Z',
};
const OPERATOR = {
  ...ADMIN,
  id: 2,
  login: 'olek',
  display_name: 'Olek Operator',
  role: 'OPERATOR',
  totp_enabled: false,
  must_change_password: true,
  locked: true,
};

beforeAll(async () => {
  await initI18n();
});

beforeEach(() => {
  useSession.setState({ session: null });
  loginAs('ADMIN');
});

it('lists users with role and state in words, not colour', async () => {
  fakeEngine({ 'GET /admin/users': () => json([ADMIN, OPERATOR]) });
  await renderAt('/users');
  const table = await screen.findByRole('grid', { name: 'Lista użytkowników' });
  const row = within(table).getByRole('row', { name: /olek/ });
  expect(row).toHaveTextContent('Olek Operator');
  expect(row).toHaveTextContent('Operator');
  expect(row).toHaveTextContent(
    'aktywne, zablokowane po nieudanych logowaniach, weryfikacja dwuetapowa nieskonfigurowana, wymaga zmiany hasła',
  );
  expect(row).toHaveTextContent('16.12.2026');
  expect(
    within(row).getByRole('button', { name: 'Resetuj dostęp użytkownika olek' }),
  ).toBeVisible();
});

it('create dialog: field errors on their fields; success closes it and refreshes the list', async () => {
  let created = false;
  const engine = fakeEngine({
    'GET /admin/users': () => json(created ? [ADMIN, OPERATOR] : [ADMIN]),
    'POST /admin/users': ({ body }) => {
      if ((body as { login: string }).login === 'admin') {
        return apiError(422, 'VALIDATION_FAILED', {
          errors: [
            { field: 'login', code: 'LOGIN_TAKEN', params: {} },
            { field: 'temp_password', code: 'PASSWORD_TOO_SHORT', params: { min_length: 12 } },
          ],
        });
      }
      created = true;
      return json(OPERATOR, 201);
    },
  });
  await renderAt('/users');
  await userEvent.click(await screen.findByRole('button', { name: 'Dodaj użytkownika' }));
  const dialog = await screen.findByRole('dialog', { name: 'Nowy użytkownik' });
  await userEvent.type(within(dialog).getByLabelText('Login'), 'admin');
  await userEvent.type(within(dialog).getByLabelText('Imię i nazwisko'), 'Olek Operator');
  await userEvent.type(within(dialog).getByLabelText('Hasło tymczasowe'), 'krotkie');
  await userEvent.click(within(dialog).getByRole('button', { name: 'Utwórz konto' }));
  expect(await within(dialog).findByLabelText('Login')).toHaveAccessibleDescription(
    /Ten login jest już zajęty\./,
  );
  expect(within(dialog).getByLabelText('Hasło tymczasowe')).toHaveAccessibleDescription(
    /co najmniej 12 znaków/,
  );

  const login = within(dialog).getByLabelText('Login');
  await userEvent.clear(login);
  await userEvent.type(login, 'olek');
  await userEvent.click(within(dialog).getByRole('radio', { name: 'Operator' }));
  await userEvent.click(within(dialog).getByRole('button', { name: 'Utwórz konto' }));
  expect(await screen.findByRole('status')).toHaveTextContent('Utworzono konto olek.');
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  expect(await screen.findByRole('row', { name: /olek/ })).toBeVisible();
  expect(
    engine.requests.filter((r) => r.path === '/admin/users' && r.method === 'POST').at(-1)?.body,
  ).toEqual({
    login: 'olek',
    display_name: 'Olek Operator',
    role: 'OPERATOR',
    temp_password: 'krotkie',
  });
});

it('edit dialog: the last-admin guard is explained inside the dialog', async () => {
  const engine = fakeEngine({
    'GET /admin/users': () => json([ADMIN]),
    'PATCH /admin/users/1': () => apiError(409, 'LAST_ADMIN'),
  });
  await renderAt('/users');
  await userEvent.click(await screen.findByRole('button', { name: 'Edytuj użytkownika admin' }));
  const dialog = await screen.findByRole('dialog', { name: 'Edycja użytkownika admin' });
  await userEvent.click(within(dialog).getByRole('checkbox', { name: 'Konto aktywne' }));
  await userEvent.click(within(dialog).getByRole('button', { name: 'Zapisz' }));
  expect(await within(dialog).findByRole('alert')).toHaveTextContent(
    'Nie można odebrać uprawnień ani dezaktywować ostatniego aktywnego administratora.',
  );
  expect(engine.requests.find((r) => r.method === 'PATCH')?.body).toEqual({
    display_name: 'Anna Admin',
    role: 'ADMIN',
    is_active: false,
  });
});

it('reset dialog: sends the new temporary password and reports success', async () => {
  const engine = fakeEngine({
    'GET /admin/users': () => json([ADMIN, OPERATOR]),
    'POST /admin/users/2/reset': () => json({ ...OPERATOR, locked: false }),
  });
  await renderAt('/users');
  await userEvent.click(
    await screen.findByRole('button', { name: 'Resetuj dostęp użytkownika olek' }),
  );
  const dialog = await screen.findByRole('dialog', { name: 'Reset dostępu: olek' });
  await userEvent.type(within(dialog).getByLabelText('Hasło tymczasowe'), 'Nowe-tymczasowe-1');
  await userEvent.click(within(dialog).getByRole('button', { name: 'Resetuj dostęp' }));
  expect(await screen.findByRole('status')).toHaveTextContent('Zresetowano dostęp do konta olek.');
  expect(engine.requests.find((r) => r.path === '/admin/users/2/reset')?.body).toEqual({
    temp_password: 'Nowe-tymczasowe-1',
  });
});
