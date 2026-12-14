import { describe, expect, it, vi } from 'vitest';

import { installNavigationGuards, isAppUrl, secureWebPreferences } from './security';

describe('secureWebPreferences', () => {
  it('enforces the hardening flags from AGENTS.md §6.10', () => {
    const prefs = secureWebPreferences('/preload.cjs');
    expect(prefs).toMatchObject({
      preload: '/preload.cjs',
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      nodeIntegrationInWorker: false,
      nodeIntegrationInSubFrames: false,
      webSecurity: true,
      allowRunningInsecureContent: false,
      webviewTag: false,
    });
  });
});

describe('isAppUrl', () => {
  const index = 'file:///C:/app/out/renderer/index.html';

  it('allows only the dev server origin in development', () => {
    expect(isAppUrl('http://localhost:5173/#/login', 'http://localhost:5173', index)).toBe(true);
    expect(isAppUrl('http://localhost:5174/', 'http://localhost:5173', index)).toBe(false);
    expect(isAppUrl('https://example.com/', 'http://localhost:5173', index)).toBe(false);
  });

  it('allows only the bundled index.html in production', () => {
    expect(isAppUrl(`${index}#/jobs`, undefined, index)).toBe(true);
    expect(isAppUrl('file:///C:/Windows/win.ini', undefined, index)).toBe(false);
    expect(isAppUrl('https://example.com/', undefined, index)).toBe(false);
    expect(isAppUrl('not a url', undefined, index)).toBe(false);
  });
});

describe('installNavigationGuards', () => {
  it('blocks foreign navigation, webviews and window.open', () => {
    const handlers = new Map<
      string,
      (event: { preventDefault: () => void }, url: string) => void
    >();
    const contents = {
      on: vi.fn(
        (name: string, handler: (event: { preventDefault: () => void }, url: string) => void) => {
          handlers.set(name, handler);
          return contents;
        },
      ),
      setWindowOpenHandler: vi.fn(),
    };
    installNavigationGuards(contents as never, (url) => url.startsWith('app://'));

    const evil = { preventDefault: vi.fn() };
    handlers.get('will-navigate')?.(evil, 'https://evil.example');
    expect(evil.preventDefault).toHaveBeenCalled();

    const ok = { preventDefault: vi.fn() };
    handlers.get('will-navigate')?.(ok, 'app://index');
    expect(ok.preventDefault).not.toHaveBeenCalled();

    const webview = { preventDefault: vi.fn() };
    handlers.get('will-attach-webview')?.(webview, '');
    expect(webview.preventDefault).toHaveBeenCalled();

    const openHandler = contents.setWindowOpenHandler.mock.calls[0]?.[0] as () => {
      action: string;
    };
    expect(openHandler()).toEqual({ action: 'deny' });
  });
});
