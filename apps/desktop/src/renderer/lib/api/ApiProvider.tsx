import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';

import { useEngine } from '../../app/EngineGate';
import { useSession } from '../../features/auth/session';
import { createApiClient, type ApiClient } from './client';
import { ApiError } from './errors';

const ApiContext = createContext<ApiClient | null>(null);

/** The engine API client. Only usable below <ApiProvider>. */
export function useApi(): ApiClient {
  const api = useContext(ApiContext);
  if (!api) throw new Error('useApi() used outside <ApiProvider>');
  return api;
}

function newQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        // 4xx answers won't change on retry; network blips and 5xx get two more tries.
        retry: (failures, error) =>
          !(error instanceof ApiError && error.status >= 400 && error.status < 500) && failures < 2,
        refetchOnWindowFocus: false,
      },
    },
  });
}

/** API client + TanStack Query for the ready engine. A 401 anywhere logs the user out. */
export function ApiProvider({ children }: { children: ReactNode }) {
  const engine = useEngine();
  const [queryClient] = useState(newQueryClient);

  const api = useMemo(
    () =>
      createApiClient({
        baseUrl: engine.baseUrl,
        engineToken: engine.token,
        getSessionToken: () => useSession.getState().session?.token ?? null,
        onUnauthorized: () => {
          useSession.getState().clear();
        },
      }),
    [engine.baseUrl, engine.token],
  );

  // Never keep one user's server data around for the next one.
  useEffect(
    () =>
      useSession.subscribe((state, previous) => {
        if (previous.session !== null && state.session === null) queryClient.clear();
      }),
    [queryClient],
  );

  return (
    <ApiContext.Provider value={api}>
      <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
    </ApiContext.Provider>
  );
}
