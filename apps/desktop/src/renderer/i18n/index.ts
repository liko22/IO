import i18n from 'i18next';
import { initReactI18next } from 'react-i18next';

import { LOCALE } from './format';
import account from './pl/account.json';
import auth from './pl/auth.json';
import common from './pl/common.json';
import components from './pl/components.json';
import errors from './pl/errors.json';
import nav from './pl/nav.json';
import pages from './pl/pages.json';
import users from './pl/users.json';

export { LOCALE } from './format';

export const defaultNS = 'common';
export const resources = {
  pl: { account, auth, common, components, errors, nav, pages, users },
} as const;
export const namespaces = Object.keys(resources.pl) as (keyof (typeof resources)['pl'])[];

/**
 * Keys that were looked up but don't exist ("ns:key"). Only key names are recorded, never
 * interpolated values. Tests assert it stays empty (src/renderer/test-setup.ts).
 */
export const missingKeys = new Set<string>();

/** Polish is the only UI language (TODO.md D11). Missing keys are bugs, not fallbacks. */
export async function initI18n(): Promise<typeof i18n> {
  await i18n.use(initReactI18next).init({
    lng: 'pl',
    fallbackLng: false,
    supportedLngs: ['pl'],
    ns: namespaces,
    defaultNS,
    resources,
    interpolation: { escapeValue: false }, // React already escapes
    returnNull: false,
    saveMissing: true,
    missingKeyHandler: (_lngs, ns, key) => {
      const id = `${ns}:${key}`;
      if (!missingKeys.has(id)) console.error(`Missing i18n key: ${id}`);
      missingKeys.add(id);
    },
  });
  // Built-in `{{x, number}}` / `{{x, datetime}}` formatters use the i18next language ('pl');
  // pin them to the full locale so the output matches format.ts.
  i18n.services.formatter?.add('number', (value: number, _lng, options) =>
    new Intl.NumberFormat(LOCALE, options as Intl.NumberFormatOptions).format(value),
  );
  i18n.services.formatter?.add('datetime', (value: Date | number, _lng, options) =>
    new Intl.DateTimeFormat(LOCALE, options as Intl.DateTimeFormatOptions).format(value),
  );
  return i18n;
}
