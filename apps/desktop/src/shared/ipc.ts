/**
 * IPC contract between main, preload and renderer. Every payload crossing a process boundary is
 * validated with these schemas on the receiving side (AGENTS.md §6.10).
 */
import { z } from 'zod';

export const IpcChannel = {
  appInfo: 'app:info',
} as const;

export const AppInfoSchema = z.object({
  version: z.string().min(1),
  platform: z.string().min(1),
});
export type AppInfo = z.infer<typeof AppInfoSchema>;

/** The API the preload exposes as `window.rw`. Keep it minimal. */
export interface RwApi {
  appInfo(): Promise<AppInfo>;
}
