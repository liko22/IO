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

it('formats *_s params as durations and *_bytes params as file sizes', () => {
  expect(
    errorMessage(new ApiError(422, 'MEDIA_DURATION_TOO_LONG', { actual_s: 2040, max_s: 1800 })),
  ).toBe('Plik trwa 34 min – maksymalna długość to 30 min.');
  expect(
    errorMessage(new ApiError(422, 'MEDIA_DURATION_TOO_SHORT', { actual_s: 0.4, min_s: 1 })),
  ).toBe('Plik trwa 0,4 s – minimalna długość to 1 s.');
  expect(
    errorMessage(
      new ApiError(422, 'MEDIA_FILE_TOO_LARGE', {
        actual_bytes: 12 * 1024 ** 3,
        max_bytes: 10 * 1024 ** 3,
      }),
    ),
  ).toBe('Plik ma 12 GB – maksymalny rozmiar to 10 GB.');
});

it('formats media numbers the Polish way', () => {
  expect(
    errorMessage(
      new ApiError(422, 'MEDIA_FPS_OUT_OF_RANGE', { fps: 119.88, min_fps: 15, max_fps: 60 }),
    ),
  ).toBe('Liczba klatek na sekundę (119,88) jest poza obsługiwanym zakresem 15–60.');
  expect(
    errorMessage(
      new ApiError(422, 'MEDIA_AUDIO_PARAMS_UNSUPPORTED', { sample_rate: 96000, channels: 6 }),
    ),
  ).toContain('(96 000 Hz, kanały: 6)'); // Polish groups digits with a no-break space
  expect(errorMessage(new ApiError(422, 'MEDIA_MULTIPLE_VIDEO_STREAMS', { count: 3 }))).toBe(
    'Plik zawiera kilka ścieżek wideo (3). Przetworzona zostanie tylko pierwsza z nich.',
  );
});
