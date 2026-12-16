// @vitest-environment jsdom
import { useQuery } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import { beforeAll, beforeEach, expect, it, vi } from 'vitest';
import { z } from 'zod';

import type { EngineStatus } from '../../../shared/ipc';
import { EngineGate } from '../../app/EngineGate';
import { useSession } from '../../features/auth/session';
import { initI18n } from '../../i18n';
import { ApiProvider, useApi } from './ApiProvider';
import { SESSION_HEADER } from './client';

const ENGINE_TOKEN = 't'.repeat(43);
const READY: EngineStatus = {
  state: 'ready',
  baseUrl: 'http://127.0.0.1:5555',
  token: ENGINE_TOKEN,
  pid: 42,
};
const fetchMock = vi.fn<typeof fetch>();

beforeAll(async () => {
  await initI18n();
});

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
  useSession.setState({
    session: {
      token: 'user-session',
      user: { id: 1, login: 'jan', displayName: 'Jan', role: 'EDITOR' },
      stage: 'FULL',
      next: null,
    },
  });
  Object.defineProperty(window, 'rw', {
    configurable: true,
    value: {
      engine: {
        status: vi.fn().mockResolvedValue(READY),
        onStatus: () => () => undefined,
        retry: vi.fn(),
      },
    },
  });
});

function Probe() {
  const api = useApi();
  const query = useQuery({
    queryKey: ['me'],
    queryFn: () => api.get('/auth/me', z.object({ login: z.string() })),
  });
  return <p>{query.status}</p>;
}

function renderProbe() {
  render(
    <EngineGate>
      <ApiProvider>
        <Probe />
      </ApiProvider>
    </EngineGate>,
  );
}

it('sends the engine token and the session token from the store', async () => {
  fetchMock.mockResolvedValue(new Response(JSON.stringify({ login: 'jan' }), { status: 200 }));
  renderProbe();
  expect(await screen.findByText('success')).toBeInTheDocument();
  expect(fetchMock.mock.calls[0]?.[1]?.headers).toMatchObject({
    Authorization: `Bearer ${ENGINE_TOKEN}`,
    [SESSION_HEADER]: 'user-session',
  });
});

it('a 401 clears the session (global logout)', async () => {
  fetchMock.mockResolvedValue(
    new Response(JSON.stringify({ code: 'AUTH_SESSION_EXPIRED', params: {} }), { status: 401 }),
  );
  renderProbe();
  await vi.waitFor(() => {
    expect(useSession.getState().session).toBeNull();
  });
  expect(fetchMock).toHaveBeenCalled();
});

it('4xx answers are not retried; the error surfaces', async () => {
  useSession.setState({ session: null });
  fetchMock.mockResolvedValue(
    new Response(JSON.stringify({ code: 'NOT_FOUND', params: {} }), { status: 404 }),
  );
  renderProbe();
  expect(await screen.findByText('error')).toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledOnce();
  expect(fetchMock.mock.calls[0]?.[1]?.headers).not.toHaveProperty(SESSION_HEADER);
});
