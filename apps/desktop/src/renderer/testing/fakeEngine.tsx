/**
 * Test helpers: a fake engine behind `fetch`, routed by "METHOD /path", plus the `window.rw`
 * bridge and seeded sessions. Only used by Vitest files.
 */
import { render, screen } from '@testing-library/react';
import { createMemoryRouter } from 'react-router';
import { vi } from 'vitest';

import type { EngineStatus, RwApi } from '../../shared/ipc';
import { App } from '../app/App';
import { routes } from '../app/routes';
import { useSession, type LoginNext, type Role } from '../features/auth/session';

export const READY: EngineStatus = {
  state: 'ready',
  baseUrl: 'http://127.0.0.1:5555',
  token: 't'.repeat(43),
  pid: 42,
};

export interface FakeRequest {
  method: string;
  path: string;
  body: unknown;
  session: string | null;
}
type Handler = (request: FakeRequest) => Response | Promise<Response>;

export const json = (body: unknown, status = 200): Response =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
export const apiError = (status: number, code: string, params: object = {}): Response =>
  json({ code, params }, status);

/**
 * Installs a fake engine. Unhandled routes fail the test loudly (500 + a thrown error in the
 * returned `unhandled` list) instead of hanging. Defaults: health, setup done, logout.
 */
export function fakeEngine(handlers: Record<string, Handler> = {}) {
  const requests: FakeRequest[] = [];
  const unhandled: string[] = [];
  const all: Record<string, Handler> = {
    'GET /reporters': () => json([]),
    'GET /jobs': () => json([]),
    'GET /health': () => json({ status: 'ok', version: '0.1.0' }),
    'GET /setup/status': () => json({ needs_admin: false }),
    'POST /auth/logout': () => new Response(null, { status: 204 }),
    ...handlers,
  };
  const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
    const url = new URL(typeof input === 'string' ? input : (input as Request).url);
    const method = init?.method ?? 'GET';
    const headers = new Headers(init?.headers);
    const request: FakeRequest = {
      method,
      path: url.pathname,
      body: typeof init?.body === 'string' ? JSON.parse(init.body) : undefined,
      session: headers.get('X-RW-Session'),
    };
    requests.push(request);
    const handler = all[`${method} ${url.pathname}`];
    if (!handler) {
      unhandled.push(`${method} ${url.pathname}`);
      return apiError(500, 'INTERNAL_ERROR');
    }
    return handler(request);
  });
  vi.stubGlobal('fetch', fetchMock);
  const bridge = {
    saveText: vi.fn<RwApi['dialog']['saveText']>().mockResolvedValue(null),
    writeText: vi.fn<RwApi['clipboard']['writeText']>().mockResolvedValue(undefined),
  };
  Object.defineProperty(window, 'rw', {
    configurable: true,
    value: {
      appInfo: vi.fn().mockResolvedValue({ version: '1.2.3', platform: 'win32' }),
      engine: {
        status: vi.fn().mockResolvedValue(READY),
        onStatus: () => () => undefined,
        retry: vi.fn(),
      },
      dialog: {
        droppedFile: vi.fn(),
        saveMedia: vi.fn(),
        openFile: vi.fn(),
        saveText: bridge.saveText,
      },
      clipboard: { writeText: bridge.writeText },
    },
  });
  return { requests, unhandled, fetchMock, bridge };
}

export const USER = { id: 7, login: 'jan', displayName: 'Jan Nowak' };

/** Seeds a fully logged-in session. */
export function loginAs(role: Role): void {
  useSession.setState({
    session: { token: 's'.repeat(43), user: { ...USER, role }, stage: 'FULL', next: null },
  });
}

/** Seeds a login that stopped at `next` (stage PASSWORD_OK). */
export function pendingLogin(next: LoginNext, role: Role = 'OPERATOR'): void {
  useSession.setState({
    session: { token: 'p'.repeat(43), user: { ...USER, role }, stage: 'PASSWORD_OK', next },
  });
}

export async function renderAt(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(<App router={router} />);
  await screen.findByRole('main');
  return router;
}
