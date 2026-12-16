/** Polish number and date formatting for everything the UI shows outside translated strings. */

export const LOCALE = 'pl-PL';

const numberFormat = new Intl.NumberFormat(LOCALE);
const dateFormat = new Intl.DateTimeFormat(LOCALE, {
  day: '2-digit',
  month: '2-digit',
  year: 'numeric',
});
const dateTimeFormat = new Intl.DateTimeFormat(LOCALE, {
  day: '2-digit',
  month: '2-digit',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
});

/** 1234567.5 → "1 234 567,5" (the group separator is a no-break space). */
export function formatNumber(value: number, options?: Intl.NumberFormatOptions): string {
  return options
    ? new Intl.NumberFormat(LOCALE, options).format(value)
    : numberFormat.format(value);
}

/** → "15.12.2026" */
export function formatDate(value: Date | number): string {
  return dateFormat.format(value);
}

/** → "15.12.2026, 14:05" */
export function formatDateTime(value: Date | number): string {
  return dateTimeFormat.format(value);
}

/** A wait in seconds, rounded up: 45 → "45 s", 125 → "2 min 5 s", 1800 → "30 min". */
export function formatDuration(seconds: number): string {
  const total = Math.max(1, Math.ceil(seconds));
  const minutes = Math.floor(total / 60);
  const rest = total % 60;
  if (minutes === 0) return `${formatNumber(rest)} s`;
  return rest === 0
    ? `${formatNumber(minutes)} min`
    : `${formatNumber(minutes)} min ${formatNumber(rest)} s`;
}
