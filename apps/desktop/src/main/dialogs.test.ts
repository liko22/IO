import { describe, expect, it } from 'vitest';

import {
  ClipboardWriteSchema,
  OpenFileRequestSchema,
  OpenFileResultSchema,
  SaveTextRequestSchema,
} from '../shared/ipc';
import { buildOpenDialogOptions, buildSaveDialogOptions, FILE_KINDS } from './dialogs';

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

describe('save-text dialog', () => {
  const request = {
    kind: 'recoveryCodes',
    title: 'Zapisz kody',
    filterName: 'Plik tekstowy',
    defaultName: 'kody-zapasowe.txt',
    content: 'ABCD-EFGH-JKMN\n',
  } as const;

  it('fixes the extension in main and suggests only a bare file name', () => {
    expect(buildSaveDialogOptions(SaveTextRequestSchema.parse(request))).toEqual({
      title: 'Zapisz kody',
      defaultPath: 'kody-zapasowe.txt',
      properties: ['showOverwriteConfirmation', 'dontAddToRecent'],
      filters: [{ name: 'Plik tekstowy', extensions: ['txt'] }],
    });
  });

  it.each([
    ['unknown kind', { ...request, kind: 'anything' }],
    ['renderer-chosen extensions', { ...request, extensions: ['exe'] }],
    ['a path instead of a file name', { ...request, defaultName: 'C:\\Windows\\x.txt' }],
    ['a relative path', { ...request, defaultName: '..\\x.txt' }],
    ['a forward-slash path', { ...request, defaultName: '../x.txt' }],
    ['oversized content', { ...request, content: 'x'.repeat(4097) }],
    ['empty content', { ...request, content: '' }],
  ])('rejects a save request with %s', (_name, payload) => {
    expect(SaveTextRequestSchema.safeParse(payload).success).toBe(false);
  });

  it('clipboard text is bounded and must be a plain object', () => {
    expect(ClipboardWriteSchema.parse({ text: 'ABCD EFGH' })).toEqual({ text: 'ABCD EFGH' });
    expect(ClipboardWriteSchema.safeParse({ text: 'x'.repeat(4097) }).success).toBe(false);
    expect(ClipboardWriteSchema.safeParse({ text: 'a', html: '<b>' }).success).toBe(false);
    expect(ClipboardWriteSchema.safeParse('a').success).toBe(false);
  });
});
