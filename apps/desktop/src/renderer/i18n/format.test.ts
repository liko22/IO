import { expect, it } from 'vitest';

import { formatDate, formatDateTime, formatDuration, formatNumber, LOCALE } from './format';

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

it('formats a wait in seconds as minutes and seconds, rounding up', () => {
  expect(formatDuration(45)).toBe('45 s');
  expect(formatDuration(0.2)).toBe('1 s');
  expect(formatDuration(60)).toBe('1 min');
  expect(formatDuration(125)).toBe('2 min 5 s');
  expect(formatDuration(1800)).toBe('30 min');
});
