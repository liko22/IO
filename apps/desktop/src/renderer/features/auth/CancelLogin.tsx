import { Button } from 'react-aria-components';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router';

import { useLogout } from './api';

/** Abandons a login that is halfway through (the engine allows logout at PASSWORD_OK). */
export function CancelLogin() {
  const { t } = useTranslation('auth');
  const logout = useLogout();
  const navigate = useNavigate();
  return (
    <p>
      <Button
        onPress={() => {
          void logout().then(() => navigate('/login', { replace: true }));
        }}
      >
        {t('cancel')}
      </Button>
    </p>
  );
}
