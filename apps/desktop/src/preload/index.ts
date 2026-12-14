import { contextBridge, ipcRenderer } from 'electron';

import { AppInfoSchema, IpcChannel, type RwApi } from '../shared/ipc';

const api: RwApi = {
  async appInfo() {
    return AppInfoSchema.parse(await ipcRenderer.invoke(IpcChannel.appInfo));
  },
};

contextBridge.exposeInMainWorld('rw', api);
