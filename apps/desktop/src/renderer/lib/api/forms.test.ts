import { beforeAll, expect, it } from 'vitest';

import { initI18n } from '../../i18n';
import { ApiError, errorMessage } from './errors';
import { describeError } from './forms';

beforeAll(async () => {
  await initI18n();
});

it('maps VALIDATION_FAILED field errors to translated messages on their fields', () => {
  const error = new ApiError(422, 'VALIDATION_FAILED', {
    errors: [
      { field: 'login', code: 'LOGIN_TAKEN', params: {} },
      { field: 'password', code: 'PASSWORD_TOO_SHORT', params: { min_length: 12 } },
      { field: 'password', code: 'PASSWORD_TOO_COMMON' },
    ],
  });
  expect(describeError(error)).toEqual({
    form: 'Formularz zawiera błędy. Popraw zaznaczone pola.',
    fields: {
      login: 'Ten login jest już zajęty.',
      password:
        'Hasło musi mieć co najmniej 12 znaków. To hasło jest zbyt popularne i łatwe do odgadnięcia. Wybierz inne.',
    },
  });
});

it('turns any other error into a form-level message', () => {
  expect(describeError(new ApiError(401, 'AUTH_INVALID_CREDENTIALS'))).toEqual({
    form: 'Nieprawidłowy login lub hasło.',
    fields: {},
  });
  expect(describeError(new Error('boom')).form).toBe('Wystąpił nieznany błąd (kod HTTP 0).');
  expect(describeError(null)).toEqual({ form: null, fields: {} });
});

it('ignores malformed field-error entries instead of crashing', () => {
  const error = new ApiError(422, 'VALIDATION_FAILED', { errors: [{ nope: 1 }, 'x'] });
  expect(describeError(error).fields).toEqual({});
});

it('shows the remaining lockout time in minutes and seconds', () => {
  expect(errorMessage(new ApiError(423, 'AUTH_LOCKED', { retry_after_s: 125 }))).toBe(
    'Konto jest tymczasowo zablokowane po zbyt wielu nieudanych próbach. Spróbuj ponownie za 2 min 5 s.',
  );
});
