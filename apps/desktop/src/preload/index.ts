import { contextBridge, ipcRenderer, webUtils, type IpcRendererEvent } from 'electron';

import {
  AppInfoSchema,
  ClipboardWriteSchema,
  EngineStatusSchema,
  IpcChannel,
  OpenFileRequestSchema,
  OpenFileResultSchema,
  SaveMediaRequestSchema,
  SaveTextRequestSchema,
  SaveTextResultSchema,
  type EngineStatus,
  type RwApi,
} from '../shared/ipc';

const api: RwApi = {
  async appInfo() {
    return AppInfoSchema.parse(await ipcRenderer.invoke(IpcChannel.appInfo));
  },
  engine: {
    async status() {
      return EngineStatusSchema.parse(await ipcRenderer.invoke(IpcChannel.engineStatus));
    },
    onStatus(listener: (status: EngineStatus) => void) {
      const handler = (_event: IpcRendererEvent, payload: unknown): void => {
        const parsed = EngineStatusSchema.safeParse(payload);
        if (parsed.success) listener(parsed.data);
      };
      ipcRenderer.on(IpcChannel.engineStatusChanged, handler);
      return () => {
        ipcRenderer.removeListener(IpcChannel.engineStatusChanged, handler);
      };
    },
    async retry() {
      await ipcRenderer.invoke(IpcChannel.engineRetry);
    },
  },
  dialog: {
    droppedFile(file) {
      return webUtils.getPathForFile(file);
    },
    async saveMedia(request) {
      return OpenFileResultSchema.parse(
        await ipcRenderer.invoke(IpcChannel.dialogSaveMedia, SaveMediaRequestSchema.parse(request)),
      );
    },
    async openFile(request) {
      const payload = OpenFileRequestSchema.parse(request);
      return OpenFileResultSchema.parse(
        await ipcRenderer.invoke(IpcChannel.dialogOpenFile, payload),
      );
    },
    async saveText(request) {
      const payload = SaveTextRequestSchema.parse(request);
      return SaveTextResultSchema.parse(
        await ipcRenderer.invoke(IpcChannel.dialogSaveText, payload),
      );
    },
  },
  clipboard: {
    async writeText(request) {
      await ipcRenderer.invoke(IpcChannel.clipboardWriteText, ClipboardWriteSchema.parse(request));
    },
  },
};

contextBridge.exposeInMainWorld('rw', api);
