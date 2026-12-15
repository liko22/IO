import { _electron as electron, type ElectronApplication } from '@playwright/test';

import { isolatedEngineEnv } from '../src/main/__fixtures__/isolated-engine-env';

/** Launches the built app with an engine that can't touch real user data or the real keyring. */
export async function launchApp(): Promise<{ app: ElectronApplication; cleanup: () => void }> {
  const isolated = isolatedEngineEnv();
  const env: Record<string, string> = {};
  for (const [key, value] of Object.entries(process.env)) {
    if (value !== undefined && !key.startsWith('RW_')) env[key] = value;
  }
  const app = await electron.launch({ args: ['.'], env: { ...env, ...isolated.env } });
  return { app, cleanup: isolated.cleanup };
}
