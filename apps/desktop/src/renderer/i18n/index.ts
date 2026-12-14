import i18n from 'i18next';
import { initReactI18next } from 'react-i18next';

import common from './pl/common.json';

export const defaultNS = 'common';
export const resources = { pl: { common } } as const;

/** Polish is the only UI language (TODO.md D11). Missing keys are bugs, not fallbacks. */
export async function initI18n(): Promise<typeof i18n> {
  await i18n.use(initReactI18next).init({
    lng: 'pl',
    fallbackLng: false,
    supportedLngs: ['pl'],
    ns: [defaultNS],
    defaultNS,
    resources,
    interpolation: { escapeValue: false }, // React already escapes
    returnNull: false,
  });
  return i18n;
}
