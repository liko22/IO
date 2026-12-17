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
  dialogSaveMedia: 'dialog:save-media',
  dialogSaveText: 'dialog:save-text',
  clipboardWriteText: 'clipboard:write-text',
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

/** Text files the renderer may save; the extension per kind lives only in main (dialogs.ts). */
export const SaveMediaRequestSchema = z.strictObject({
  title: z.string().min(1).max(200),
  extension: z.enum(['mp4', 'mov', 'mp3']),
});
export type SaveMediaRequest = z.infer<typeof SaveMediaRequestSchema>;
export const SaveKindSchema = z.enum(['recoveryCodes']);
export type SaveKind = z.infer<typeof SaveKindSchema>;

/** Small texts only (recovery codes, a TOTP key): nothing big or binary crosses this bridge. */
export const MAX_IPC_TEXT = 4096;

export const SaveTextRequestSchema = z.strictObject({
  kind: SaveKindSchema,
  title: z.string().min(1).max(200),
  filterName: z.string().min(1).max(200),
  /** A bare suggested file name; the folder is the user's choice in the dialog. */
  defaultName: z
    .string()
    .min(1)
    .max(100)
    .regex(/^[^\\/:*?"<>|]+$/),
  content: z.string().min(1).max(MAX_IPC_TEXT),
});
export type SaveTextRequest = z.infer<typeof SaveTextRequestSchema>;

/** Where the file was written, or `null` when the user cancelled. */
export const SaveTextResultSchema = OpenFileResultSchema;
export type SaveTextResult = OpenFileResult;

export const ClipboardWriteSchema = z.strictObject({ text: z.string().max(MAX_IPC_TEXT) });
export type ClipboardWrite = z.infer<typeof ClipboardWriteSchema>;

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
    droppedFile(file: File): string;
    saveMedia(request: SaveMediaRequest): Promise<OpenFileResult>;
    openFile(request: OpenFileRequest): Promise<OpenFileResult>;
    /** Native "save as" dialog; main writes `content` (UTF-8) to the chosen file. */
    saveText(request: SaveTextRequest): Promise<SaveTextResult>;
  };
  clipboard: {
    /** Plain-text clipboard write, done by main (the renderer has no clipboard permission). */
    writeText(request: ClipboardWrite): Promise<void>;
  };
}
