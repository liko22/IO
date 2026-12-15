/**
 * Typed client for the engine API. Every response is validated with zod (AGENTS.md §7), errors
 * become `ApiError` codes, and a 401 is reported once through `onUnauthorized` (→ logout).
 * Request and response bodies are never logged: they can contain personal data.
 */
import type { z } from 'zod';

import { ApiError, ErrorBodySchema } from './errors';

/** Header carrying the user's session token. `Authorization` carries the per-launch engine token. */
export const SESSION_HEADER = 'X-RW-Session';

export interface ApiClientOptions {
  baseUrl: string;
  engineToken: string;
  getSessionToken: () => string | null;
  onUnauthorized: () => void;
  fetch?: typeof fetch;
}

type Method = 'GET' | 'POST' | 'PATCH' | 'DELETE';

export interface ApiClient {
  get<T>(path: string, schema: z.ZodType<T>): Promise<T>;
  post<T>(path: string, schema: z.ZodType<T>, body?: unknown): Promise<T>;
  patch<T>(path: string, schema: z.ZodType<T>, body?: unknown): Promise<T>;
  del<T>(path: string, schema: z.ZodType<T>): Promise<T>;
}

export function createApiClient(options: ApiClientOptions): ApiClient {
  const doFetch = options.fetch ?? globalThis.fetch.bind(globalThis);

  async function request<T>(
    method: Method,
    path: string,
    schema: z.ZodType<T>,
    body?: unknown,
  ): Promise<T> {
    if (!path.startsWith('/')) throw new Error(`API path must start with "/": ${path}`);
    const headers: Record<string, string> = {
      Authorization: `Bearer ${options.engineToken}`,
      Accept: 'application/json',
    };
    const session = options.getSessionToken();
    if (session !== null) headers[SESSION_HEADER] = session;
    const init: RequestInit = { method, headers, cache: 'no-store' };
    if (body !== undefined) {
      headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(body);
    }

    let response: Response;
    try {
      response = await doFetch(`${options.baseUrl}${path}`, init);
    } catch {
      throw new ApiError(0, 'NETWORK_ERROR');
    }
    const payload: unknown =
      response.status === 204 ? undefined : await response.json().catch(() => undefined);

    if (!response.ok) {
      if (response.status === 401) options.onUnauthorized();
      const parsed = ErrorBodySchema.safeParse(payload);
      throw parsed.success
        ? new ApiError(response.status, parsed.data.code, parsed.data.params)
        : new ApiError(response.status, 'UNKNOWN_ERROR');
    }
    const parsed = schema.safeParse(payload);
    if (!parsed.success) throw new ApiError(response.status, 'RESPONSE_INVALID');
    return parsed.data;
  }

  return {
    get: (path, schema) => request('GET', path, schema),
    post: (path, schema, body) => request('POST', path, schema, body),
    patch: (path, schema, body) => request('PATCH', path, schema, body),
    del: (path, schema) => request('DELETE', path, schema),
  };
}
