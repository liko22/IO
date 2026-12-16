import { Navigate, type RouteObject } from 'react-router';

import { AccountPage } from '../features/account/AccountPage';
import { ChangePasswordStep } from '../features/auth/ChangePasswordStep';
import { LoginPage } from '../features/auth/LoginPage';
import { SetupPage } from '../features/auth/SetupPage';
import { TotpSetupStep, TotpVerifyStep } from '../features/auth/TotpSteps';
import { JobsPage } from '../features/jobs/JobsPage';
import { ReportersPage } from '../features/reporters/ReportersPage';
import { UsersPage } from '../features/users/UsersPage';
import { RequireAuth, RequireRole, RequireStep } from './guards';
import { Layout } from './Layout';
import { NotFoundPage } from './StatusPages';

export const routes: RouteObject[] = [
  {
    path: '/',
    element: <Layout />,
    children: [
      { path: 'setup', element: <SetupPage /> },
      { path: 'login', element: <LoginPage /> },
      {
        path: 'login/password',
        element: (
          <RequireStep step="CHANGE_PASSWORD">
            <ChangePasswordStep />
          </RequireStep>
        ),
      },
      {
        path: 'login/totp-setup',
        element: (
          <RequireStep step="TOTP_SETUP">
            <TotpSetupStep />
          </RequireStep>
        ),
      },
      {
        path: 'login/totp-verify',
        element: (
          <RequireStep step="TOTP_VERIFY">
            <TotpVerifyStep />
          </RequireStep>
        ),
      },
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
