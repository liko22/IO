import { Navigate, type RouteObject } from 'react-router';

import { AccountPage } from '../features/account/AccountPage';
import { LoginPage } from '../features/auth/LoginPage';
import { JobsPage } from '../features/jobs/JobsPage';
import { ReportersPage } from '../features/reporters/ReportersPage';
import { UsersPage } from '../features/users/UsersPage';
import { RequireAuth, RequireRole } from './guards';
import { Layout } from './Layout';
import { NotFoundPage } from './StatusPages';

export const routes: RouteObject[] = [
  {
    path: '/',
    element: <Layout />,
    children: [
      { path: 'login', element: <LoginPage /> },
      {
        element: <RequireAuth />,
        children: [
          { index: true, element: <Navigate to="/jobs" replace /> },
          { path: 'jobs', element: <JobsPage /> },
          { path: 'reporters', element: <ReportersPage /> },
          {
            path: 'users',
            element: (
              <RequireRole roles={['ADMIN']}>
                <UsersPage />
              </RequireRole>
            ),
          },
          { path: 'account', element: <AccountPage /> },
        ],
      },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
];
