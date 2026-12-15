import { useState } from 'react';
import { createHashRouter, RouterProvider } from 'react-router';

import { ApiProvider } from '../lib/api/ApiProvider';
import { EngineGate } from './EngineGate';
import { routes } from './routes';

type Router = ReturnType<typeof createHashRouter>;

/**
 * Engine gate → API/query providers → router. Hash routing because the packaged renderer is
 * loaded from file://. Tests pass a memory router.
 */
export function App({ router: injected }: { router?: Router }) {
  const [router] = useState(() => injected ?? createHashRouter(routes));
  return (
    <EngineGate>
      <ApiProvider>
        <RouterProvider router={router} />
      </ApiProvider>
    </EngineGate>
  );
}
