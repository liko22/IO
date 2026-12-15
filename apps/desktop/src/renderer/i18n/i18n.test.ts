/**
 * i18n completeness (AGENTS.md §7): every key used in code exists, every engine error code is
 * translated, plural families have all Polish forms, and those forms are right.
 */
import i18n from 'i18next';
import { beforeAll, describe, expect, it } from 'vitest';

import { EngineStatusSchema } from '../../shared/ipc';
import { defaultNS, initI18n, namespaces, resources } from './index';

type Tree = { [key: string]: string | Tree };
/** Every renderer source file as text, keyed by path relative to this file ("../app/App.tsx"). */
const SOURCES = import.meta.glob<string>(
  ['../**/*.{ts,tsx}', '!../**/*.test.{ts,tsx}', '!../**/*.d.ts'],
  {
    query: '?raw',
    import: 'default',
    eager: true,
  },
);
const INDEX_HTML = import.meta.glob<string>('../index.html', {
  query: '?raw',
  import: 'default',
  eager: true,
})['../index.html'];
const PLURAL_SUFFIXES = ['_one', '_few', '_many', '_other'] as const;

function flatten(tree: Tree, prefix = ''): Map<string, string> {
  const out = new Map<string, string>();
  for (const [key, value] of Object.entries(tree)) {
    const path = prefix ? `${prefix}.${key}` : key;
    if (typeof value === 'string') out.set(path, value);
    else for (const [k, v] of flatten(value, path)) out.set(k, v);
  }
  return out;
}

const catalog = new Map<string, string>(); // "ns:key" → text
for (const ns of namespaces) {
  for (const [k, v] of flatten(resources.pl[ns])) catalog.set(`${ns}:${k}`, v);
}

/** A key resolves to a string, or (with `count`) to a plural family. */
function hasKey(id: string): boolean {
  return catalog.has(id) || PLURAL_SUFFIXES.some((s) => catalog.has(id + s));
}
function hasPrefix(id: string): boolean {
  return [...catalog.keys()].some((k) => k.startsWith(id));
}

interface Usage {
  file: string;
  id: string;
  dynamic: boolean;
}

/** Static `t('key')`, `t("ns:key")`, `i18nKey="key"` and template-prefix `t(`a.b.${x}`)` calls. */
function usages(): Usage[] {
  const found: Usage[] = [];
  for (const [file, src] of Object.entries(SOURCES)) {
    // `useTranslation('ns')`, `useTranslation(['ns', …])` or `getFixedT(lng, 'ns')`.
    const fileNs =
      /(?:useTranslation\(\s*\[?\s*|getFixedT\(\s*[^,()]+,\s*)['"]([\w-]+)['"]/.exec(src)?.[1] ??
      defaultNS;
    const qualify = (key: string): string => (key.includes(':') ? key : `${fileNs}:${key}`);
    for (const m of src.matchAll(/\bt\(\s*(['"])([^'"]+)\1/g)) {
      found.push({ file, id: qualify(m[2] ?? ''), dynamic: false });
    }
    for (const m of src.matchAll(/\bi18nKey=(['"])([^'"]+)\1/g)) {
      found.push({ file, id: qualify(m[2] ?? ''), dynamic: false });
    }
    for (const m of src.matchAll(/\bt\(\s*`([^`$]*)\$\{/g)) {
      found.push({ file, id: qualify(m[1] ?? ''), dynamic: true });
    }
  }
  return found;
}

describe('catalog ↔ code', () => {
  it('finds the usages it is meant to check (guards the scanner itself)', () => {
    expect(Object.keys(SOURCES)).toContain('../app/EngineGate.tsx');
    const ids = usages().map((u) => u.id);
    expect(ids).toContain('common:engine.retry');
    expect(ids).toContain('components:fileField.choose');
    expect(ids).toContain('common:engine.errors.'); // template prefix in EngineGate
  });

  it('every key used in code exists in i18n/pl', () => {
    const missing = usages()
      .filter((u) => !(u.dynamic ? hasPrefix(u.id) : hasKey(u.id)))
      .map((u) => `${u.file}: ${u.id}`);
    expect(missing).toEqual([]);
  });

  it('every engine status error code has a translation', () => {
    const failed = EngineStatusSchema.options.find((o) => o.shape.state.value === 'failed');
    const codes = failed && 'code' in failed.shape ? failed.shape.code.options : [];
    expect(codes.length).toBeGreaterThan(0);
    for (const code of codes) expect(catalog.has(`common:engine.errors.${code}`), code).toBe(true);
  });

  it('every file-dialog kind has a filter label', () => {
    expect(catalog.has('components:fileField.filters.media')).toBe(true);
    expect(catalog.has('components:fileField.filters.image')).toBe(true);
  });

  it('has no empty translations', () => {
    expect([...catalog].filter(([, v]) => v.trim() === '').map(([k]) => k)).toEqual([]);
  });

  it('the page is declared Polish', () => {
    expect(INDEX_HTML).toMatch(/<html lang="pl">/);
  });
});

describe('Polish plurals', () => {
  beforeAll(async () => {
    await initI18n();
  });

  it('every plural family has _one, _few, _many and _other, and no bare key', () => {
    const problems: string[] = [];
    const families = new Set(
      [...catalog.keys()].flatMap((k) => {
        const s = PLURAL_SUFFIXES.find((suffix) => k.endsWith(suffix));
        return s ? [k.slice(0, -s.length)] : [];
      }),
    );
    for (const family of families) {
      for (const s of PLURAL_SUFFIXES) {
        if (!catalog.has(family + s)) problems.push(`${family}${s} missing`);
      }
      if (catalog.has(family)) problems.push(`${family} has a bare key next to plural forms`);
    }
    expect(problems).toEqual([]);
  });

  it.each([
    [0, '0 plików'],
    [1, '1 plik'],
    [2, '2 pliki'],
    [4, '4 pliki'],
    [5, '5 plików'],
    [12, '12 plików'],
    [14, '14 plików'],
    [22, '22 pliki'],
    [25, '25 plików'],
    [112, '112 plików'],
    [1.5, '1,5 pliku'],
    [12345, '12 345 plików'],
  ])('%d → "%s"', (count, expected) => {
    expect(i18n.t('units.files', { count })).toBe(expected);
  });
});
