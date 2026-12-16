/**
 * Engine API types, generated from OpenAPI into ./schema.d.ts (`pnpm gen:api`, TODO.md E1.3).
 * Never hand-write a type the engine already defines (AGENTS.md §7): use `ApiSchemas['X']` for
 * request bodies and declare response validators with `apiSchema<'X'>()`.
 */
import type { z } from 'zod';

import type { components } from './schema';

export type ApiSchemas = components['schemas'];

type Missing<Actual, Expected> = Exclude<keyof Expected, keyof Actual>;
type Extra<Actual, Expected> = Exclude<keyof Actual, keyof Expected>;

/** Resolves to `unknown` when the key sets match, otherwise to a type naming the difference. */
type SameKeys<Actual, Expected> = [Missing<Actual, Expected>, Extra<Actual, Expected>] extends [
  never,
  never,
]
  ? unknown
  : {
      'zod schema keys differ from the engine schema': {
        missing: Missing<Actual, Expected>;
        extra: Extra<Actual, Expected>;
      };
    };

/**
 * Ties a zod response validator to the generated type of engine schema `Name`. It compiles only
 * when the validator's output has exactly the engine's top-level keys and each value is assignable
 * to the engine's type (a validator may be stricter, e.g. `z.literal('ok')` for a `string`).
 * So after `pnpm gen:api`, a renamed, added or removed engine field breaks `pnpm typecheck`.
 */
export function apiSchema<Name extends keyof ApiSchemas>() {
  return <S extends z.ZodType<ApiSchemas[Name]>>(
    schema: S & SameKeys<z.output<S>, ApiSchemas[Name]>,
  ): S => schema;
}
