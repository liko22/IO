import { beforeAll, expect, it } from 'vitest';

import { initI18n, resources } from '../../i18n';
import { ApiError, errorMessage } from './errors';

/** The engine's ErrorCode enum, read from source until E1.3 generates the API types. */
const ENGINE_ERRORS = Object.values(
  import.meta.glob<string>('../../../../../../engine/rw_engine/errors.py', {
    query: '?raw',
    import: 'default',
    eager: true,
  }),
)[0];

beforeAll(async () => {
  await initI18n();
});

it('every engine ErrorCode has a Polish translation (AGENTS.md §7)', () => {
  expect(ENGINE_ERRORS, 'engine/rw_engine/errors.py not found').toBeDefined();
  const enumBody = /class ErrorCode\(StrEnum\):([\s\S]*?)\n\n/.exec(ENGINE_ERRORS ?? '')?.[1] ?? '';
  const codes = [...enumBody.matchAll(/^\s+([A-Z][A-Z0-9_]*)\s*=\s*"\1"/gm)].map((m) => m[1]);
  expect(codes.length).toBeGreaterThanOrEqual(6);
  const missing = codes.filter((code) => code === undefined || !(code in resources.pl.errors));
  expect(missing).toEqual([]);
});

it('translates a known code with its params', () => {
  expect(errorMessage(new ApiError(0, 'NETWORK_ERROR'))).toBe(
    'Brak połączenia z silnikiem przetwarzania.',
  );
  expect(errorMessage(new ApiError(502, 'UNKNOWN_ERROR'))).toBe(
    'Wystąpił nieznany błąd (kod HTTP 502).',
  );
});

it('falls back to the generic message for unknown codes and non-API errors, without a missing key', () => {
  expect(errorMessage(new ApiError(418, 'SOMETHING_NEW', { lng: 'en', ns: 'common' }))).toBe(
    'Wystąpił nieznany błąd (kod HTTP 418).',
  );
  expect(errorMessage(new Error('boom'))).toBe('Wystąpił nieznany błąd (kod HTTP 0).');
});

it("engine params can't override t() options", () => {
  const error = new ApiError(500, 'INTERNAL_ERROR', { ns: 'pages', lng: 'en', keySeparator: '_' });
  expect(errorMessage(error)).toBe('Wystąpił nieoczekiwany błąd silnika przetwarzania.');
});
