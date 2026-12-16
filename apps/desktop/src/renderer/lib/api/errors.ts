import i18n from 'i18next';
import { z } from 'zod';

import { formatBytes, formatDuration } from '../../i18n/format';
import errors from '../../i18n/pl/errors.json';

/** Codes produced by the client itself, next to the engine's `ErrorCode`s. */
export type ClientErrorCode = 'NETWORK_ERROR' | 'RESPONSE_INVALID' | 'UNKNOWN_ERROR';
type ErrorKey = keyof typeof errors;

/** The engine's error body (AGENTS.md §7: errors are codes, not prose). */
export const ErrorBodySchema = z.object({
  code: z.string().regex(/^[A-Z][A-Z0-9_]*$/),
  params: z.record(z.string(), z.unknown()).default({}),
});

export class ApiError extends Error {
  constructor(
    /** HTTP status; 0 when the request never got a response. */
    readonly status: number,
    readonly code: string,
    readonly params: Readonly<Record<string, unknown>> = {},
  ) {
    super(code);
    this.name = 'ApiError';
  }
}

function isKnown(code: string): code is ErrorKey {
  return Object.hasOwn(errors, code);
}

/**
 * Display forms of unit-suffixed engine params: `actual_s` → `actual` ("34 min"), `max_bytes` →
 * `max` ("10 GB"). Translations use the short name; the raw value stays available too.
 */
function formattedParams(params: Readonly<Record<string, unknown>>): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [key, value] of Object.entries(params)) {
    if (typeof value !== 'number') continue;
    if (key.endsWith('_s')) out[key.slice(0, -2)] = formatDuration(value);
    else if (key.endsWith('_bytes')) out[key.slice(0, -6)] = formatBytes(value);
  }
  return out;
}

/**
 * Polish message for any error. Unknown codes (e.g. from a newer engine) get the generic text
 * instead of a missing-key bug. Engine params go to `replace` so they can't override t() options.
 */
export function errorMessage(error: unknown): string {
  const t = i18n.getFixedT(null, 'errors');
  if (!(error instanceof ApiError)) return t('UNKNOWN_ERROR', { replace: { status: 0 } });
  if (!isKnown(error.code)) return t('UNKNOWN_ERROR', { replace: { status: error.status } });
  const count = error.params['count'];
  return t(error.code, {
    replace: { status: error.status, ...error.params, ...formattedParams(error.params) },
    ...(typeof count === 'number' ? { count } : {}),
  });
}
