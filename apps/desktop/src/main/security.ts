/**
 * Electron hardening (AGENTS.md §6.10). Pure helpers, so they can be unit-tested without Electron.
 */
import type { WebContents, WebPreferences } from 'electron';

export function secureWebPreferences(preloadPath: string): WebPreferences {
  return {
    preload: preloadPath,
    contextIsolation: true,
    sandbox: true,
    nodeIntegration: false,
    nodeIntegrationInWorker: false,
    nodeIntegrationInSubFrames: false,
    webSecurity: true,
    allowRunningInsecureContent: false,
    experimentalFeatures: false,
    webviewTag: false,
    spellcheck: false,
    devTools: true,
  };
}

/**
 * True when `url` is the app's own renderer: the dev server origin in development,
 * or the bundled index.html file in production.
 */
export function isAppUrl(
  url: string,
  devServerUrl: string | undefined,
  indexFileUrl: string,
): boolean {
  let parsed: URL;
  try {
    parsed = new URL(url);
  } catch {
    return false;
  }
  if (devServerUrl !== undefined) {
    return parsed.origin === new URL(devServerUrl).origin;
  }
  const index = new URL(indexFileUrl);
  return parsed.protocol === 'file:' && parsed.pathname === index.pathname;
}

/** Blocks navigation away from the app, new windows, and <webview> attachment. */
export function installNavigationGuards(
  contents: Pick<WebContents, 'on' | 'setWindowOpenHandler'>,
  isAllowed: (url: string) => boolean,
): void {
  contents.on('will-navigate', (event, url) => {
    if (!isAllowed(url)) event.preventDefault();
  });
  contents.on('will-redirect', (event, url) => {
    if (!isAllowed(url)) event.preventDefault();
  });
  contents.on('will-attach-webview', (event) => {
    event.preventDefault();
  });
  contents.setWindowOpenHandler(() => ({ action: 'deny' }));
}
