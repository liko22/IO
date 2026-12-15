import { describe, expect, it, vi } from 'vitest';
import { z } from 'zod';

import { createApiClient, SESSION_HEADER, type ApiClientOptions } from './client';
import { ApiError } from './errors';

const ENGINE_TOKEN = 'e'.repeat(43);
const Schema = z.object({ version: z.string() });

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function setup(response: Response | Error, session: string | null = null) {
  const fetch = vi.fn<typeof globalThis.fetch>(() =>
    response instanceof Error ? Promise.reject(response) : Promise.resolve(response),
  );
  const onUnauthorized = vi.fn();
  const options: ApiClientOptions = {
    baseUrl: 'http://127.0.0.1:5555',
    engineToken: ENGINE_TOKEN,
    getSessionToken: () => session,
    onUnauthorized,
    fetch,
  };
  return { api: createApiClient(options), fetch, onUnauthorized };
}

function sentHeaders(fetch: ReturnType<typeof setup>['fetch']): Record<string, string> {
  return (fetch.mock.calls[0]?.[1]?.headers ?? {}) as Record<string, string>;
}

async function rejection(promise: Promise<unknown>): Promise<ApiError> {
  const error: unknown = await promise.then(
    () => undefined,
    (e: unknown) => e,
  );
  expect(error).toBeInstanceOf(ApiError);
  return error as ApiError;
}

describe('requests', () => {
  it('sends the engine token, no session header when logged out, and parses the body', async () => {
    const { api, fetch } = setup(json(200, { version: '0.1.0', extra: 1 }));
    await expect(api.get('/health', Schema)).resolves.toEqual({ version: '0.1.0' });
    expect(fetch).toHaveBeenCalledWith(
      'http://127.0.0.1:5555/health',
      expect.objectContaining({ method: 'GET', cache: 'no-store' }),
    );
    expect(sentHeaders(fetch)).toEqual({
      Authorization: `Bearer ${ENGINE_TOKEN}`,
      Accept: 'application/json',
    });
  });

  it('adds the session header and a JSON body when there is one', async () => {
    const { api, fetch } = setup(json(200, { version: 'x' }), 'session-token');
    await api.post('/things', Schema, { name: 'Zażółć' });
    expect(sentHeaders(fetch)).toMatchObject({
      [SESSION_HEADER]: 'session-token',
      'Content-Type': 'application/json',
    });
    expect(fetch.mock.calls[0]?.[1]?.body).toBe('{"name":"Zażółć"}');
  });

  it('accepts 204 No Content with a schema that allows undefined', async () => {
    const { api } = setup(new Response(null, { status: 204 }));
    await expect(api.del('/things/1', z.undefined())).resolves.toBeUndefined();
  });

  it('refuses relative paths', async () => {
    const { api, fetch } = setup(json(200, {}));
    await expect(api.get('health', Schema)).rejects.toThrow('must start with "/"');
    expect(fetch).not.toHaveBeenCalled();
  });
});

describe('errors', () => {
  it('turns an engine error body into ApiError with code and params', async () => {
    const body = { code: 'MEDIA_DURATION_TOO_LONG', params: { actual_s: 2040, max_s: 1800 } };
    const { api, onUnauthorized } = setup(json(422, body));
    const error = await rejection(api.post('/media/probe', Schema, {}));
    expect(error).toMatchObject({ status: 422, code: body.code, params: body.params });
    expect(onUnauthorized).not.toHaveBeenCalled();
  });

  it('reports a 401 once through onUnauthorized, then throws', async () => {
    const { api, onUnauthorized } = setup(json(401, { code: 'AUTH_SESSION_EXPIRED', params: {} }));
    const error = await rejection(api.get('/auth/me', Schema));
    expect(error.code).toBe('AUTH_SESSION_EXPIRED');
    expect(onUnauthorized).toHaveBeenCalledOnce();
  });

  it('maps a network failure to NETWORK_ERROR', async () => {
    const { api } = setup(new TypeError('Failed to fetch'));
    expect(await rejection(api.get('/health', Schema))).toMatchObject({
      status: 0,
      code: 'NETWORK_ERROR',
    });
  });

  it('maps a response that fails the schema to RESPONSE_INVALID', async () => {
    const { api } = setup(json(200, { version: 42 }));
    expect((await rejection(api.get('/health', Schema))).code).toBe('RESPONSE_INVALID');
  });

  it('maps a non-JSON or malformed error body to UNKNOWN_ERROR with the status', async () => {
    const { api } = setup(new Response('<html>Bad gateway</html>', { status: 502 }));
    expect(await rejection(api.get('/health', Schema))).toMatchObject({
      status: 502,
      code: 'UNKNOWN_ERROR',
    });
    const second = setup(json(400, { code: 'lowercase is not a code' }));
    expect((await rejection(second.api.get('/health', Schema))).code).toBe('UNKNOWN_ERROR');
  });
});
