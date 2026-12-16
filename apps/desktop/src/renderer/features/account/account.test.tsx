// @vitest-environment jsdom
import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeAll, beforeEach, expect, it } from 'vitest';

import { initI18n } from '../../i18n';
import { apiError, fakeEngine, json, loginAs, renderAt } from '../../testing/fakeEngine';
import { useSession } from '../auth/session';

beforeAll(async () => {
  await initI18n();
});

beforeEach(() => {
  useSession.setState({ session: null });
  loginAs('EDITOR');
});

async function change(current: string, next: string): Promise<void> {
  await userEvent.type(await screen.findByLabelText('Obecne hasło'), current);
  await userEvent.type(screen.getByLabelText('Nowe hasło'), next);
  await userEvent.type(screen.getByLabelText('Powtórz nowe hasło'), next);
  await userEvent.click(screen.getByRole('button', { name: 'Zmień hasło' }));
}

it('shows who is logged in', async () => {
  fakeEngine();
  await renderAt('/account');
  expect(await screen.findByRole('heading', { level: 1, name: 'Moje konto' })).toBeVisible();
  expect(screen.getByText('jan')).toBeVisible();
  expect(screen.getByText('Redaktor')).toBeVisible();
});

it('a wrong current password is a field error and keeps the user logged in', async () => {
  fakeEngine({
    'POST /auth/password': () =>
      apiError(422, 'VALIDATION_FAILED', {
        errors: [{ field: 'current_password', code: 'CURRENT_PASSWORD_INVALID', params: {} }],
      }),
  });
  await renderAt('/account');
  await change('zle-haslo', 'Nowe-dlugie-haslo-1');
  expect(await screen.findByLabelText('Obecne hasło')).toHaveAccessibleDescription(
    'Obecne hasło jest nieprawidłowe.',
  );
  expect(useSession.getState().session?.stage).toBe('FULL');
});

it('success clears the form and says the other sessions were ended', async () => {
  fakeEngine({ 'POST /auth/password': () => json({ next: null }) });
  await renderAt('/account');
  await change('Stare-dlugie-haslo-1', 'Nowe-dlugie-haslo-1');
  expect(await screen.findByRole('status')).toHaveTextContent('Pozostałe sesje tego konta');
  expect(screen.getByLabelText('Obecne hasło')).toHaveValue('');
});
