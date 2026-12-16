/**
 * Type-level tests for `apiSchema`: `pnpm typecheck` fails if any `@ts-expect-error` below stops
 * being an error, i.e. if the helper stops catching drift from the generated engine types.
 */
import { z } from 'zod';

import { HealthSchema } from './health';
import { apiSchema } from './types';

const health = apiSchema<'HealthResponse'>();

describe('apiSchema', () => {
  it('accepts a validator matching the engine schema and returns it unchanged', () => {
    const schema = z.object({ status: z.string(), version: z.string() });
    expect(health(schema)).toBe(schema);
    expect(HealthSchema.parse({ status: 'ok', version: '0.1.0' })).toEqual({
      status: 'ok',
      version: '0.1.0',
    });
  });

  it('rejects validators that drift from the engine schema (compile-time)', () => {
    // @ts-expect-error -- missing `version`
    health(z.object({ status: z.string() }));
    // @ts-expect-error -- `uptime` doesn't exist in the engine schema
    health(z.object({ status: z.string(), version: z.string(), uptime: z.number() }));
    // @ts-expect-error -- `version` is a string in the engine schema
    health(z.object({ status: z.string(), version: z.number() }));
    expect(true).toBe(true);
  });
});
