import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

import { app, BrowserWindow, ipcMain, session, type IpcMainInvokeEvent } from 'electron';

import { AppInfoSchema, IpcChannel, type AppInfo } from '../shared/ipc';
import { installNavigationGuards, isAppUrl, secureWebPreferences } from './security';

const devServerUrl = app.isPackaged ? undefined : process.env['ELECTRON_RENDERER_URL'];
const indexHtmlPath = join(import.meta.dirname, '../renderer/index.html');
const indexFileUrl = pathToFileURL(indexHtmlPath).href;
const isAllowedUrl = (url: string): boolean => isAppUrl(url, devServerUrl, indexFileUrl);

/** IPC requests are only honoured when they come from our own renderer frame. */
function assertTrustedSender(event: IpcMainInvokeEvent): void {
  const url = event.senderFrame?.url ?? '';
  if (!isAllowedUrl(url)) throw new Error('IPC from untrusted frame');
}

function registerIpc(): void {
  ipcMain.handle(IpcChannel.appInfo, (event): AppInfo => {
    assertTrustedSender(event);
    return AppInfoSchema.parse({ version: app.getVersion(), platform: process.platform });
  });
}

function createWindow(): BrowserWindow {
  const win = new BrowserWindow({
    width: 1280,
    height: 800,
    minWidth: 960,
    minHeight: 640,
    show: false,
    title: 'RW Anonimizator',
    webPreferences: secureWebPreferences(join(import.meta.dirname, '../preload/index.cjs')),
  });
  installNavigationGuards(win.webContents, isAllowedUrl);
  win.once('ready-to-show', () => {
    win.show();
  });
  if (devServerUrl !== undefined) {
    void win.loadURL(devServerUrl);
  } else {
    void win.loadFile(indexHtmlPath);
  }
  return win;
}

app.enableSandbox();

void app.whenReady().then(() => {
  // No camera, microphone, notifications, geolocation… — the renderer never needs them.
  session.defaultSession.setPermissionRequestHandler((_wc, _permission, callback) => {
    callback(false);
  });
  session.defaultSession.setPermissionCheckHandler(() => false);
  registerIpc();
  createWindow();
  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});
