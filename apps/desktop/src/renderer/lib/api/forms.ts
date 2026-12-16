/**
 * Turns an engine error into what a form shows: a message per field (the 422 VALIDATION_FAILED
 * format from E3.2: `params.errors = [{field, code, params}]`) and one form-level message.
 */
import { z } from 'zod';

import { ApiError, errorMessage } from './errors';

const FieldErrorSchema = z.object({
  field: z.string().min(1),
  code: z.string().min(1),
  params: z.record(z.string(), z.unknown()).default({}),
});

export interface FormErrors {
  /** Message for the whole form (shown in a Notice), or null when there's no error. */
  form: string | null;
  /** Translated messages keyed by the engine's field name. */
  fields: Partial<Record<string, string>>;
}

export function describeError(error: unknown): FormErrors {
  if (error === null || error === undefined) return { form: null, fields: {} };
  const fields: Record<string, string> = {};
  if (error instanceof ApiError && error.code === 'VALIDATION_FAILED') {
    const entries: unknown = error.params['errors'];
    for (const entry of Array.isArray(entries) ? entries : []) {
      const parsed = FieldErrorSchema.safeParse(entry);
      if (!parsed.success) continue;
      const { field, code, params } = parsed.data;
      const message = errorMessage(new ApiError(error.status, code, params));
      fields[field] = fields[field] === undefined ? message : `${fields[field]} ${message}`;
    }
  }
  return { form: errorMessage(error), fields };
}
