import { join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

import { app, BrowserWindow, dialog, ipcMain, session, type IpcMainInvokeEvent } from 'electron';

import {
  AppInfoSchema,
  IpcChannel,
  OpenFileRequestSchema,
  type AppInfo,
  type EngineStatus,
  type OpenFileResult,
} from '../shared/ipc';
import { buildOpenDialogOptions } from './dialogs';
import { EngineSupervisor } from './engine';
import { installNavigationGuards, isAppUrl, secureWebPreferences } from './security';

const devServerUrl = app.isPackaged ? undefined : process.env['ELECTRON_RENDERER_URL'];
const indexHtmlPath = join(import.meta.dirname, '../renderer/index.html');
const indexFileUrl = pathToFileURL(indexHtmlPath).href;
const isAllowedUrl = (url: string): boolean => isAppUrl(url, devServerUrl, indexFileUrl);

/**
 * Development runs the engine from source through uv. The packaged layout (bundled Python) comes
 * with the installer (backlog B13). `RW_ENGINE_DIR` / `RW_UV` override the defaults.
 */
const engineDir = process.env['RW_ENGINE_DIR'] ?? resolve(app.getAppPath(), '..', '..', 'engine');
const supervisor = new EngineSupervisor({
  engine: {
    command: process.env['RW_UV'] ?? 'uv',
    args: ['run', '--project', engineDir, 'rw-engine', '--port', '0', '--exit-on-stdin-eof'],
    cwd: engineDir,
  },
  // A page loaded from file:// sends `Origin: null`. The bearer token, not CORS, is the real guard.
  allowedOrigins: devServerUrl !== undefined ? [new URL(devServerUrl).origin] : ['null'],
});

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
  ipcMain.handle(IpcChannel.engineStatus, (event): EngineStatus => {
    assertTrustedSender(event);
    return supervisor.getStatus();
  });
  ipcMain.handle(IpcChannel.engineRetry, (event): void => {
    assertTrustedSender(event);
    if (supervisor.getStatus().state === 'failed') supervisor.start();
  });
  ipcMain.handle(
    IpcChannel.dialogOpenFile,
    async (event, payload: unknown): Promise<OpenFileResult> => {
      assertTrustedSender(event);
      const options = buildOpenDialogOptions(OpenFileRequestSchema.parse(payload));
      const win = BrowserWindow.fromWebContents(event.sender);
      const result = win
        ? await dialog.showOpenDialog(win, options)
        : await dialog.showOpenDialog(options);
      const [path] = result.filePaths;
      return result.canceled || path === undefined ? null : { path };
    },
  );
  supervisor.on('status', (status) => {
    for (const win of BrowserWindow.getAllWindows()) {
      win.webContents.send(IpcChannel.engineStatusChanged, status);
    }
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
  supervisor.start();
  createWindow();
  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on('will-quit', () => {
  supervisor.stop();
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});
