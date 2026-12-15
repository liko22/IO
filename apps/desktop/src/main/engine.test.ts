import { existsSync } from 'node:fs';
import { join, resolve } from 'node:path';

import { afterEach, describe, expect, it, onTestFinished } from 'vitest';

import type { EngineStatus } from '../shared/ipc';
import {
  backoffMs,
  EngineSupervisor,
  MAX_RESTARTS,
  newSessionToken,
  parseReadyLine,
} from './engine';
import { isolatedEngineEnv } from './__fixtures__/isolated-engine-env';

const FAKE = resolve(import.meta.dirname, '__fixtures__/fake-engine.mjs');
const ENGINE_DIR = resolve(import.meta.dirname, '../../../../engine');
const noSleep = (): Promise<void> => Promise.resolve();

function isAlive(pid: number): boolean {
  try {
    process.kill(pid, 0); // signal 0 = existence check (also on Windows)
    return true;
  } catch {
    return false;
  }
}

async function waitFor(
  sup: EngineSupervisor,
  pred: (s: EngineStatus) => boolean,
  timeoutMs = 15_000,
): Promise<EngineStatus> {
  if (pred(sup.getStatus())) return sup.getStatus();
  return new Promise((resolvePromise, reject) => {
    const timer = setTimeout(() => {
      reject(new Error(`timeout; last status ${JSON.stringify(sup.getStatus())}`));
    }, timeoutMs);
    const onStatus = (s: EngineStatus): void => {
      if (pred(s)) {
        clearTimeout(timer);
        sup.off('status', onStatus);
        resolvePromise(s);
      }
    };
    sup.on('status', onStatus);
  });
}

function fakeSupervisor(mode: string): EngineSupervisor {
  return new EngineSupervisor({
    engine: {
      command: process.execPath,
      args: [FAKE],
      cwd: import.meta.dirname,
      env: { FAKE_MODE: mode },
    },
    allowedOrigins: ['http://localhost:5173'],
    readyTimeoutMs: 3_000,
    sleep: noSleep,
  });
}

const running: EngineSupervisor[] = [];
afterEach(() => {
  for (const sup of running.splice(0)) sup.stop();
});

describe('pure helpers', () => {
  it('parses only well-formed ready lines', () => {
    expect(parseReadyLine('{"port": 5000, "pid": 12}')).toEqual({ port: 5000, pid: 12 });
    expect(parseReadyLine('{"port": 0, "pid": 12}')).toBeNull();
    expect(parseReadyLine('{"port": "5000", "pid": 12}')).toBeNull();
    expect(parseReadyLine('{"level": "INFO"}')).toBeNull();
    expect(parseReadyLine('not json')).toBeNull();
  });

  it('backs off exponentially with a cap', () => {
    expect([0, 1, 2, 3, 4, 10].map(backoffMs)).toEqual([500, 1000, 2000, 4000, 8000, 8000]);
  });

  it('creates unique 256-bit tokens', () => {
    const a = newSessionToken();
    expect(a).toMatch(/^[A-Za-z0-9_-]{43}$/);
    expect(newSessionToken()).not.toBe(a);
  });
});

describe('EngineSupervisor (fake engine)', () => {
  it('reports ready with a working base URL and token', async () => {
    const sup = fakeSupervisor('ok');
    running.push(sup);
    sup.start();
    const status = await waitFor(sup, (s) => s.state === 'ready');
    if (status.state !== 'ready') throw new Error('unreachable');
    const res = await fetch(`${status.baseUrl}/health`, {
      headers: { Authorization: `Bearer ${status.token}` },
    });
    expect(res.status).toBe(200);
  });

  it('restarts after a crash with a fresh token', async () => {
    const sup = fakeSupervisor('ok');
    running.push(sup);
    sup.start();
    const first = await waitFor(sup, (s) => s.state === 'ready');
    if (first.state !== 'ready') throw new Error('unreachable');
    process.kill(first.pid);
    const second = await waitFor(sup, (s) => s.state === 'ready' && s.pid !== first.pid);
    if (second.state !== 'ready') throw new Error('unreachable');
    expect(second.token).not.toBe(first.token);
    expect(isAlive(first.pid)).toBe(false);
  });

  it.each([
    ['exit-on-start', 'ENGINE_START_FAILED'],
    ['silent', 'ENGINE_START_FAILED'],
  ])(
    'gives up after %s × MAX_RESTARTS and reports %s',
    async (mode, code) => {
      const sup = fakeSupervisor(mode);
      running.push(sup);
      const states: string[] = [];
      sup.on('status', (s) => states.push(s.state));
      sup.start();
      const failed = await waitFor(sup, (s) => s.state === 'failed', 30_000);
      expect(failed).toEqual({ state: 'failed', code });
      expect(states.filter((s) => s === 'starting').length).toBeGreaterThanOrEqual(
        MAX_RESTARTS + 1,
      );
    },
    40_000,
  );

  it('stop() kills the engine', async () => {
    const sup = fakeSupervisor('ok');
    sup.start();
    const status = await waitFor(sup, (s) => s.state === 'ready');
    if (status.state !== 'ready') throw new Error('unreachable');
    sup.stop();
    await new Promise((r) => setTimeout(r, 300));
    expect(isAlive(status.pid)).toBe(false);
    expect(sup.getStatus()).toEqual({ state: 'stopped' });
  });
});

describe('EngineSupervisor (real Python engine via uv)', () => {
  it('starts, recovers after the interpreter is killed, and leaves no orphans', async () => {
    const isolated = isolatedEngineEnv();
    onTestFinished(isolated.cleanup);
    const sup = new EngineSupervisor({
      engine: {
        command: 'uv',
        args: ['run', '--project', ENGINE_DIR, 'rw-engine', '--port', '0', '--exit-on-stdin-eof'],
        cwd: ENGINE_DIR,
        env: isolated.env,
      },
      allowedOrigins: ['http://localhost:5173'],
    });
    running.push(sup);
    sup.start();
    const first = await waitFor(sup, (s) => s.state === 'ready', 60_000);
    if (first.state !== 'ready') throw new Error('unreachable');
    // The engine opened and migrated its encrypted DB in the throwaway data dir.
    expect(existsSync(join(isolated.dataDir, 'rw.db'))).toBe(true);

    process.kill(first.pid); // kill the Python interpreter itself, as in Task Manager
    const second = await waitFor(sup, (s) => s.state === 'ready' && s.pid !== first.pid, 60_000);
    if (second.state !== 'ready') throw new Error('unreachable');

    sup.stop();
    await new Promise((r) => setTimeout(r, 1_000));
    expect(isAlive(first.pid)).toBe(false);
    expect(isAlive(second.pid)).toBe(false);
  }, 120_000);
});
