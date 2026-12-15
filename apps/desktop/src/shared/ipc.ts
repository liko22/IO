/**
 * IPC contract between main, preload and renderer. Every payload crossing a process boundary is
 * validated with these schemas on the receiving side (AGENTS.md §6.10).
 */
import { z } from 'zod';

export const IpcChannel = {
  appInfo: 'app:info',
  engineStatus: 'engine:status',
  engineStatusChanged: 'engine:status-changed',
  engineRetry: 'engine:retry',
  dialogOpenFile: 'dialog:open-file',
} as const;

export const AppInfoSchema = z.object({
  version: z.string().min(1),
  platform: z.string().min(1),
});
export type AppInfo = z.infer<typeof AppInfoSchema>;

export const EngineStatusSchema = z.discriminatedUnion('state', [
  z.object({ state: z.literal('stopped') }),
  z.object({ state: z.literal('starting') }),
  z.object({
    state: z.literal('ready'),
    baseUrl: z.url({ protocol: /^http$/, hostname: /^127\.0\.0\.1$/ }),
    token: z.string().min(32),
    pid: z.number().int().positive(),
  }),
  z.object({
    state: z.literal('failed'),
    code: z.enum(['ENGINE_START_FAILED', 'ENGINE_CRASHED']),
  }),
]);
export type EngineStatus = z.infer<typeof EngineStatusSchema>;

/** File kinds the open dialog offers; the extensions per kind live only in main (dialogs.ts). */
export const FileKindSchema = z.enum(['media', 'image']);
export type FileKind = z.infer<typeof FileKindSchema>;

/** Dialog labels are already translated by the renderer (i18n lives there). */
export const OpenFileRequestSchema = z.strictObject({
  kind: FileKindSchema,
  title: z.string().min(1).max(200),
  filterName: z.string().min(1).max(200),
});
export type OpenFileRequest = z.infer<typeof OpenFileRequestSchema>;

/** `null` when the user cancelled the dialog. */
export const OpenFileResultSchema = z.strictObject({ path: z.string().min(1) }).nullable();
export type OpenFileResult = z.infer<typeof OpenFileResultSchema>;

/** The API the preload exposes as `window.rw`. Keep it minimal. */
export interface RwApi {
  appInfo(): Promise<AppInfo>;
  engine: {
    status(): Promise<EngineStatus>;
    /** Subscribes to status changes; returns the unsubscribe function. */
    onStatus(listener: (status: EngineStatus) => void): () => void;
    retry(): Promise<void>;
  };
  dialog: {
    /** Native "open file" dialog limited to the extensions of `kind`. */
    openFile(request: OpenFileRequest): Promise<OpenFileResult>;
  };
}
