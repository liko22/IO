import { expect, test } from '@playwright/test';

import { launchApp } from './launch';

interface DialogCall {
  title?: string;
  properties?: string[];
  filters?: { name: string; extensions: string[] }[];
}

type OpenFile = (req: unknown) => Promise<{ path: string } | null>;
const openFile = (req: unknown): Promise<{ path: string } | null> =>
  (globalThis as unknown as { rw: { dialog: { openFile: OpenFile } } }).rw.dialog.openFile(req);

test('open-file bridge: main picks the filters, returns the path or null on cancel', async () => {
  const { app, cleanup } = await launchApp();
  try {
    const page = await app.firstWindow();
    // The real dialog is modal and native; replace it in main and record what it was asked for.
    await app.evaluate(({ dialog }) => {
      const g = globalThis as unknown as { dialogCalls: unknown[]; nextResult: unknown };
      g.dialogCalls = [];
      g.nextResult = { canceled: false, filePaths: ['C:\\Użytkownicy\\ą ę\\klip.mp4'] };
      dialog.showOpenDialog = ((...args: unknown[]) => {
        g.dialogCalls.push(args.at(-1));
        return Promise.resolve(g.nextResult);
      }) as typeof dialog.showOpenDialog;
    });

    const chosen = await page.evaluate(openFile, {
      kind: 'media',
      title: 'Wybierz plik',
      filterName: 'Wideo',
    });
    expect(chosen).toEqual({ path: 'C:\\Użytkownicy\\ą ę\\klip.mp4' });

    const calls = await app.evaluate(
      () => (globalThis as unknown as { dialogCalls: DialogCall[] }).dialogCalls,
    );
    expect(calls).toEqual([
      {
        title: 'Wybierz plik',
        properties: ['openFile', 'dontAddToRecent'],
        filters: [{ name: 'Wideo', extensions: ['mp4', 'mov', 'mp3'] }],
      },
    ]);

    await app.evaluate(() => {
      (globalThis as unknown as { nextResult: unknown }).nextResult = {
        canceled: true,
        filePaths: [],
      };
    });
    expect(
      await page.evaluate(openFile, { kind: 'image', title: 't', filterName: 'f' }),
    ).toBeNull();

    // A renderer trying to pick its own extensions is refused before anything opens.
    await expect(
      page.evaluate(openFile, { kind: 'media', title: 't', filterName: 'f', extensions: ['exe'] }),
    ).rejects.toThrow();
    expect(
      await app.evaluate(
        () => (globalThis as unknown as { dialogCalls: unknown[] }).dialogCalls.length,
      ),
    ).toBe(2);
  } finally {
    await app.close();
    cleanup();
  }
});
