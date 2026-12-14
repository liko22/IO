/**
 * Spawns and supervises the Python engine (TODO.md E0.4). Contract: engine/rw_engine/cli.py.
 *
 * - A fresh 256-bit token per launch, handed over via env, never on the command line.
 * - The engine prints `{"port": N, "pid": P}` on stdout when it accepts connections; we then
 *   poll `/health` with the token before reporting `ready`.
 * - Unexpected exits are restarted with exponential backoff, at most MAX_RESTARTS times in a row.
 * - stdin stays piped: if Electron dies, the pipe closes and the engine exits by itself.
 * - On Windows the process tree is killed (`uv.exe` → `python.exe` launcher → interpreter).
 */
import { spawn, spawnSync, type ChildProcess } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { EventEmitter } from 'node:events';
import { createInterface } from 'node:readline';

import { z } from 'zod';

import type { EngineStatus } from '../shared/ipc';

export const MAX_RESTARTS = 3;
const READY_TIMEOUT_MS = 120_000; // first `uv run` may need to sync the venv
const HEALTH_POLL_MS = 200;
const STABLE_UPTIME_MS = 30_000; // a run this long resets the restart counter

const ReadyLineSchema = z.object({
  port: z.number().int().min(1).max(65535),
  pid: z.number().int().positive(),
});
export type ReadyLine = z.infer<typeof ReadyLineSchema>;

/** Parses the engine's readiness line; anything else on stdout is ignored. */
export function parseReadyLine(line: string): ReadyLine | null {
  try {
    const result = ReadyLineSchema.safeParse(JSON.parse(line));
    return result.success ? result.data : null;
  } catch {
    return null;
  }
}

/** Delay before restart attempt `attempt` (0-based): 0.5 s, 1 s, 2 s, … capped at 8 s. */
export function backoffMs(attempt: number): number {
  return Math.min(500 * 2 ** attempt, 8_000);
}

export function newSessionToken(): string {
  return randomBytes(32).toString('base64url');
}

export interface EngineCommand {
  command: string;
  args: string[];
  cwd: string;
  env?: NodeJS.ProcessEnv;
}

export interface SupervisorOptions {
  engine: EngineCommand;
  /** Renderer origins the engine's CORS policy must accept. */
  allowedOrigins: string[];
  readyTimeoutMs?: number;
  sleep?: (ms: number) => Promise<void>;
}

const defaultSleep = (ms: number): Promise<void> =>
  new Promise((resolve) => {
    setTimeout(resolve, ms);
  });

export function killTree(child: ChildProcess): void {
  if (child.pid === undefined || child.exitCode !== null) return;
  if (process.platform === 'win32') {
    spawnSync('taskkill', ['/pid', String(child.pid), '/T', '/F'], { windowsHide: true });
  } else {
    child.kill('SIGTERM');
  }
}

export class EngineSupervisor extends EventEmitter<{ status: [EngineStatus] }> {
  private child: ChildProcess | null = null;
  private status: EngineStatus = { state: 'stopped' };
  private consecutiveFailures = 0;
  private stopping = false;
  private generation = 0;
  private readonly sleep: (ms: number) => Promise<void>;

  constructor(private readonly opts: SupervisorOptions) {
    super();
    this.sleep = opts.sleep ?? defaultSleep;
  }

  getStatus(): EngineStatus {
    return this.status;
  }

  /** Starts the engine (or restarts it after `failed`, resetting the retry budget). */
  start(): void {
    this.stopping = false;
    this.consecutiveFailures = 0;
    void this.launch();
  }

  stop(): void {
    this.stopping = true;
    this.generation += 1;
    if (this.child) killTree(this.child);
    this.child = null;
    this.setStatus({ state: 'stopped' });
  }

  /** False once stop() or a newer launch happened. A method, so TS doesn't narrow it across awaits. */
  private isCurrent(generation: number): boolean {
    return generation === this.generation && !this.stopping;
  }

  private setStatus(status: EngineStatus): void {
    this.status = status;
    this.emit('status', status);
  }

  private async launch(): Promise<void> {
    const generation = ++this.generation;
    if (this.child) killTree(this.child);
    this.setStatus({ state: 'starting' });

    const token = newSessionToken();
    const { engine } = this.opts;
    const child = spawn(engine.command, engine.args, {
      cwd: engine.cwd,
      env: {
        ...process.env,
        ...engine.env,
        RW_SESSION_TOKEN: token,
        RW_ALLOWED_ORIGINS: JSON.stringify(this.opts.allowedOrigins),
        PYTHONUTF8: '1',
      },
      stdio: ['pipe', 'pipe', 'pipe'],
      shell: false,
      windowsHide: true,
    });
    this.child = child;
    const startedAt = Date.now();

    // Engine logs (stderr) are already redacted JSON; forward them for debugging.
    child.stderr.on('data', (chunk: Buffer) => process.stderr.write(chunk));
    child.on('error', () => {
      // spawn failure (e.g. `uv` not on PATH): handled by the 'exit'/'close' path below.
    });

    const ready = await new Promise<ReadyLine | null>((resolve) => {
      const timer = setTimeout(() => {
        resolve(null);
      }, this.opts.readyTimeoutMs ?? READY_TIMEOUT_MS);
      const lines = createInterface({ input: child.stdout });
      lines.on('line', (line) => {
        const parsed = parseReadyLine(line);
        if (parsed) {
          clearTimeout(timer);
          resolve(parsed);
        }
      });
      child.once('close', () => {
        clearTimeout(timer);
        resolve(null);
      });
    });

    if (!this.isCurrent(generation)) return; // stopped or superseded meanwhile

    if (ready === null || !(await this.waitHealthy(ready.port, token, generation))) {
      killTree(child);
      await this.onFailure(generation, 'ENGINE_START_FAILED');
      return;
    }

    this.setStatus({
      state: 'ready',
      baseUrl: `http://127.0.0.1:${ready.port}`,
      token,
      pid: ready.pid,
    });

    child.once('close', () => {
      if (!this.isCurrent(generation)) return;
      if (Date.now() - startedAt >= STABLE_UPTIME_MS) this.consecutiveFailures = 0;
      void this.onFailure(generation, 'ENGINE_CRASHED');
    });
  }

  private async waitHealthy(port: number, token: string, generation: number): Promise<boolean> {
    const deadline = Date.now() + 10_000;
    while (Date.now() < deadline && this.isCurrent(generation)) {
      try {
        const res = await fetch(`http://127.0.0.1:${port}/health`, {
          headers: { Authorization: `Bearer ${token}` },
        });
        if (res.ok) return true;
      } catch {
        // not accepting yet
      }
      await this.sleep(HEALTH_POLL_MS);
    }
    return false;
  }

  private async onFailure(
    generation: number,
    code: 'ENGINE_START_FAILED' | 'ENGINE_CRASHED',
  ): Promise<void> {
    if (!this.isCurrent(generation)) return;
    if (this.consecutiveFailures >= MAX_RESTARTS) {
      this.child = null;
      this.setStatus({ state: 'failed', code });
      return;
    }
    const delay = backoffMs(this.consecutiveFailures);
    this.consecutiveFailures += 1;
    this.setStatus({ state: 'starting' });
    await this.sleep(delay);
    if (!this.isCurrent(generation)) return;
    await this.launch();
  }
}
