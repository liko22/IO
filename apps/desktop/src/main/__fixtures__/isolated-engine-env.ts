/**
 * Environment for tests that start the real engine: a throwaway data dir, injected DB/field keys,
 * and keyring's own "fail" backend, so a test can never create a database under %LOCALAPPDATA% or
 * touch the real Windows Credential Manager.
 */
import { randomBytes } from 'node:crypto';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

export interface IsolatedEngineEnv {
  env: Record<string, string>;
  dataDir: string;
  cleanup: () => void;
}

export function isolatedEngineEnv(): IsolatedEngineEnv {
  const root = mkdtempSync(join(tmpdir(), 'rw-test-'));
  const dataDir = join(root, 'Dane ąęś');
  return {
    env: {
      // Bound the CPU pools of concurrent SCRFD and ArcFace sessions during E2E.
      RW_ONNX_INTRA_OP_THREADS: '2',
      RW_DATA_DIR: dataDir,
      RW_DB_KEY: randomBytes(32).toString('hex'),
      RW_FIELD_KEY: randomBytes(32).toString('hex'),
      PYTHON_KEYRING_BACKEND: 'keyring.backends.fail.Keyring',
    },
    dataDir,
    cleanup: () => {
      rmSync(root, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
    },
  };
}
