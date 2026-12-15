import { expect, it } from 'vitest';

import { OpenFileRequestSchema, OpenFileResultSchema } from '../shared/ipc';
import { buildOpenDialogOptions, FILE_KINDS } from './dialogs';

it('takes the extensions from the main-side table, single file only', () => {
  expect(
    buildOpenDialogOptions({ kind: 'media', title: 'Wybierz plik', filterName: 'Wideo' }),
  ).toEqual({
    title: 'Wybierz plik',
    properties: ['openFile', 'dontAddToRecent'],
    filters: [{ name: 'Wideo', extensions: ['mp4', 'mov', 'mp3'] }],
  });
  expect(buildOpenDialogOptions({ kind: 'image', title: 't', filterName: 'f' }).filters).toEqual([
    { name: 'f', extensions: [...FILE_KINDS.image] },
  ]);
});

it.each([
  ['unknown kind', { kind: 'exe', title: 't', filterName: 'f' }],
  [
    'renderer-chosen extensions',
    { kind: 'media', title: 't', filterName: 'f', extensions: ['exe'] },
  ],
  ['oversized title', { kind: 'media', title: 'x'.repeat(201), filterName: 'f' }],
  ['empty filter name', { kind: 'media', title: 't', filterName: '' }],
  ['not an object', 'media'],
])('rejects a request with %s', (_name, payload) => {
  expect(OpenFileRequestSchema.safeParse(payload).success).toBe(false);
});

it('accepts a chosen path or a cancel, nothing else', () => {
  expect(OpenFileResultSchema.parse(null)).toBeNull();
  expect(OpenFileResultSchema.parse({ path: 'C:\\Użytkownicy\\ą ę\\klip.mp4' })).toEqual({
    path: 'C:\\Użytkownicy\\ą ę\\klip.mp4',
  });
  expect(OpenFileResultSchema.safeParse({ path: '' }).success).toBe(false);
  expect(OpenFileResultSchema.safeParse({ paths: ['a'] }).success).toBe(false);
});
