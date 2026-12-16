import { useTranslation } from 'react-i18next';

import { FormField } from '../../components/FormField';

/** A new password typed twice. The mismatch is checked here; every other rule by the engine. */
export function NewPasswordFields({
  label,
  repeatLabel,
  value,
  repeat,
  onChange,
  onRepeatChange,
  error,
  mismatch,
}: {
  label: string;
  repeatLabel: string;
  value: string;
  repeat: string;
  onChange: (value: string) => void;
  onRepeatChange: (value: string) => void;
  error: string | undefined;
  mismatch: boolean;
}) {
  const { t } = useTranslation('auth');
  return (
    <>
      <FormField
        label={label}
        type="password"
        autoComplete="new-password"
        isRequired
        value={value}
        onChange={onChange}
        description={t('fields.passwordHint')}
        error={error}
      />
      <FormField
        label={repeatLabel}
        type="password"
        autoComplete="new-password"
        isRequired
        value={repeat}
        onChange={onRepeatChange}
        error={mismatch ? t('fields.passwordsDiffer') : undefined}
      />
    </>
  );
}
