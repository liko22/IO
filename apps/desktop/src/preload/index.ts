import { contextBridge, ipcRenderer, type IpcRendererEvent } from 'electron';

import {
  AppInfoSchema,
  EngineStatusSchema,
  IpcChannel,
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
};

contextBridge.exposeInMainWorld('rw', api);
