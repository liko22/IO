import { expect, it } from 'vitest';

import { formatDate, formatDateTime, formatNumber, LOCALE } from './format';

it('uses the pl-PL locale', () => {
  expect(LOCALE).toBe('pl-PL');
});

it('formats numbers with a decimal comma and no-break-space grouping', () => {
  expect(formatNumber(1.5)).toBe('1,5');
  expect(formatNumber(1234567.25)).toBe('1 234 567,25');
  expect(formatNumber(0.25, { style: 'percent' })).toBe('25%');
});

it('formats dates as dd.mm.yyyy', () => {
  const d = new Date(2026, 11, 5, 9, 7);
  expect(formatDate(d)).toBe('05.12.2026');
  expect(formatDateTime(d)).toBe('05.12.2026, 09:07');
});
