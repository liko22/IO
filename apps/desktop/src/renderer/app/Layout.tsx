import type { MouseEvent } from 'react';
import { Button, Link, RouterProvider as AriaRouterProvider } from 'react-aria-components';
import { useTranslation } from 'react-i18next';
import { Outlet, useHref, useLocation, useNavigate, type NavigateOptions } from 'react-router';

import { useSession, type Role } from '../features/auth/session';

declare module 'react-aria-components' {
  interface RouterConfig {
    routerOptions: NavigateOptions;
  }
}

interface NavItem {
  href: string;
  label: 'jobs' | 'reporters' | 'users' | 'account';
  roles?: readonly Role[];
}

/** Navigation. `roles` only hides the link; the route itself is guarded by RequireRole. */
export const NAV_ITEMS: readonly NavItem[] = [
  { href: '/jobs', label: 'jobs' },
  { href: '/reporters', label: 'reporters' },
  { href: '/users', label: 'users', roles: ['ADMIN'] },
  { href: '/account', label: 'account' },
];

function focusMain(event: MouseEvent<HTMLAnchorElement>): void {
  // "#main" would be read as a route by the hash router; move focus instead.
  event.preventDefault();
  document.getElementById('main')?.focus();
}

/** Skip link, header, navigation (when logged in) and the main landmark. */
export function Layout() {
  const { t } = useTranslation(['nav', 'common']);
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const session = useSession((s) => s.session);
  const clear = useSession((s) => s.clear);

  const logout = (): void => {
    // The engine-side logout (POST /auth/logout) is added with E3.3.
    clear();
    void navigate('/login', { replace: true });
  };

  return (
    <AriaRouterProvider navigate={(to, opts) => void navigate(to, opts)} useHref={useHref}>
      <a href="#main" className="skip-link" onClick={focusMain}>
        {t('skipLink')}
      </a>
      <header className="app-header">
        <p className="app-name">{t('common:appName')}</p>
        {session && (
          <p>
            {t('loggedInAs', {
              name: session.user.displayName,
              role: t(`roles.${session.user.role}`),
            })}
          </p>
        )}
      </header>
      {session && (
        <nav aria-label={t('label')}>
          <ul>
            {NAV_ITEMS.filter((i) => !i.roles || i.roles.includes(session.user.role)).map((i) => (
              <li key={i.href}>
                <Link
                  href={i.href}
                  {...(pathname.startsWith(i.href) && { 'aria-current': 'page' })}
                >
                  {t(i.label)}
                </Link>
              </li>
            ))}
            <li>
              <Button onPress={logout}>{t('logout')}</Button>
            </li>
          </ul>
        </nav>
      )}
      <main id="main" tabIndex={-1}>
        <Outlet />
      </main>
    </AriaRouterProvider>
  );
}
