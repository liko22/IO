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

/**
 * A duration in seconds. Under a minute it keeps one decimal ("0,4 s", "45 s"); from a minute up
 * it shows whole seconds rounded up ("2 min 5 s", "30 min"), so a value just over a limit never
 * reads as the limit itself.
 */
export function formatDuration(seconds: number): string {
  if (seconds < 60) return `${formatNumber(Math.max(0, seconds), { maximumFractionDigits: 1 })} s`;
  const total = Math.ceil(seconds);
  const minutes = Math.floor(total / 60);
  const rest = total % 60;
  return rest === 0
    ? `${formatNumber(minutes)} min`
    : `${formatNumber(minutes)} min ${formatNumber(rest)} s`;
}

const BYTE_UNITS = ['B', 'KB', 'MB', 'GB', 'TB'] as const;

/**
 * A file size in binary units with the labels Windows Explorer uses (1 KB = 1024 B), rounded up
 * to one decimal: 10 GiB → "10 GB", one byte more → "10,1 GB".
 */
export function formatBytes(bytes: number): string {
  let value = Math.max(0, bytes);
  let unit = 0;
  while (value >= 1024 && unit < BYTE_UNITS.length - 1) {
    value /= 1024;
    unit += 1;
  }
  const shown = unit === 0 ? value : Math.ceil(value * 10) / 10;
  return `${formatNumber(shown, { maximumFractionDigits: 1, useGrouping: false })} ${BYTE_UNITS[unit] ?? 'B'}`;
}
