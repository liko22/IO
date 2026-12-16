import { expect, it } from 'vitest';

import {
  formatBytes,
  formatDate,
  formatDateTime,
  formatDuration,
  formatNumber,
  LOCALE,
} from './format';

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

it('formats a duration in seconds as minutes and seconds', () => {
  expect(formatDuration(45)).toBe('45 s');
  expect(formatDuration(0.4)).toBe('0,4 s');
  expect(formatDuration(59.5)).toBe('59,5 s');
  expect(formatDuration(0)).toBe('0 s');
  expect(formatDuration(60)).toBe('1 min');
  expect(formatDuration(125)).toBe('2 min 5 s');
  expect(formatDuration(1800)).toBe('30 min');
  expect(formatDuration(2040)).toBe('34 min');
  expect(formatDuration(1801)).toBe('30 min 1 s');
  expect(formatDuration(60.2)).toBe('1 min 1 s'); // over a minute: whole seconds, rounded up
});

it('formats file sizes in binary units, as Windows Explorer shows them, rounding up', () => {
  expect(formatBytes(0)).toBe('0 B');
  expect(formatBytes(1023)).toBe('1023 B');
  expect(formatBytes(1536)).toBe('1,5 KB');
  expect(formatBytes(10 * 1024 ** 3)).toBe('10 GB');
  expect(formatBytes(10 * 1024 ** 3 + 1)).toBe('10,1 GB');
  expect(formatBytes(1.5 * 1024 ** 4)).toBe('1,5 TB');
});
