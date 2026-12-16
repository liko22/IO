import i18n from 'i18next';
import { z } from 'zod';

import { formatDuration } from '../../i18n/format';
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
 * Polish message for any error. Unknown codes (e.g. from a newer engine) get the generic text
 * instead of a missing-key bug. Engine params go to `replace` so they can't override t() options.
 */
export function errorMessage(error: unknown): string {
  const t = i18n.getFixedT(null, 'errors');
  if (!(error instanceof ApiError)) return t('UNKNOWN_ERROR', { replace: { status: 0 } });
  if (!isKnown(error.code)) return t('UNKNOWN_ERROR', { replace: { status: error.status } });
  const count = error.params['count'];
  const retryAfter = error.params['retry_after_s'];
  return t(error.code, {
    replace: {
      status: error.status,
      ...error.params,
      // AUTH_LOCKED: "2 min 5 s" reads better than "125 s".
      ...(typeof retryAfter === 'number' && { retry_after: formatDuration(retryAfter) }),
    },
    ...(typeof count === 'number' ? { count } : {}),
  });
}
