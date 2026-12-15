import { afterEach, expect } from 'vitest';

import { missingKeys } from './i18n';

// Any test that renders a missing translation (including dynamic keys) fails.
afterEach(() => {
  const missing = [...missingKeys];
  missingKeys.clear();
  expect(missing, 'missing i18n keys').toEqual([]);
});
