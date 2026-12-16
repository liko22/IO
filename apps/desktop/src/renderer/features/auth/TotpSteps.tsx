import { useState, type SyntheticEvent } from 'react';
import { Button, Form, ToggleButton } from 'react-aria-components';
import { useTranslation } from 'react-i18next';

import { FormField } from '../../components/FormField';
import { Notice } from '../../components/Notice';
import { ApiError } from '../../lib/api/errors';
import { describeError } from '../../lib/api/forms';
import { useTotpConfirm, useTotpSetup, useTotpVerify } from './api';
import { CancelLogin } from './CancelLogin';
import { RecoveryCodes } from './RecoveryCodes';
import { useSession } from './session';

/** Wrong-code errors belong on the code field; everything else (e.g. lockout) above the form. */
const CODE_ERRORS = new Set(['TOTP_INVALID', 'RECOVERY_CODE_INVALID']);
/** Warn when this few recovery codes are left (E4.3 returns the count). */
const FEW_RECOVERY_CODES = 3;

function codeErrors(error: unknown): { field: string | undefined; form: string | null } {
  const { form } = describeError(error);
  return error instanceof ApiError && CODE_ERRORS.has(error.code)
    ? { field: form ?? undefined, form: null }
    : { field: undefined, form };
}

/** "ABCDEFGH…" → "ABCD EFGH …" so the key can be typed into a phone without losing place. */
export function groupKey(key: string): string {
  return key.match(/.{1,4}/g)?.join(' ') ?? key;
}

/**
 * The engine's QR is inline SVG markup (segno `svg_inline`), which has no `xmlns`. As a
 * standalone image the namespace is required, so add it. Shown through `<img>`: SVG loaded as an
 * image can't run script, and no engine markup is ever inserted into the DOM.
 */
export function svgDataUrl(svg: string): string {
  const standalone = /^<svg\b[^>]*\sxmlns=/.test(svg)
    ? svg
    : svg.replace(/^<svg\b/, '<svg xmlns="http://www.w3.org/2000/svg"');
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(standalone)}`;
}

function SixDigitField({
  value,
  onChange,
  error,
}: {
  value: string;
  onChange: (value: string) => void;
  error: string | undefined;
}) {
  const { t } = useTranslation('auth');
  return (
    <FormField
      label={t('totp.code')}
      description={t('totp.codeHint')}
      inputMode="numeric"
      autoComplete="one-time-code"
      maxLength={6}
      isRequired
      value={value}
      onChange={(typed) => {
        onChange(typed.replace(/\D/g, ''));
      }}
      error={error}
    />
  );
}

/** First TOTP enrollment (E4.2): QR + manual key → confirm a code → recovery codes. */
export function TotpSetupStep() {
  const { t } = useTranslation('auth');
  const setup = useTotpSetup();
  const confirm = useTotpConfirm();
  const login = useSession((s) => s.session?.user.login ?? '');
  const [code, setCode] = useState('');
  const [copied, setCopied] = useState(false);

  if (confirm.data) return <RecoveryCodes codes={confirm.data.recovery_codes} login={login} />;

  const errors = codeErrors(confirm.error);
  const submit = (event: SyntheticEvent): void => {
    event.preventDefault();
    confirm.mutate({ code });
  };

  return (
    <>
      <h1>{t('totp.setupTitle')}</h1>
      <p>{t('totp.setupIntro')}</p>
      {setup.isPending && <p role="status">{t('totp.loading')}</p>}
      {setup.error && <Notice tone="error">{describeError(setup.error).form}</Notice>}
      {setup.data && (
        <>
          <img className="qr" src={svgDataUrl(setup.data.qr_svg)} alt={t('totp.qrAlt')} />
          <p>{t('totp.manualIntro')}</p>
          <p>
            <code aria-label={t('totp.manualKeyLabel')} className="manual-key">
              {groupKey(setup.data.manual_key)}
            </code>{' '}
            <Button
              onPress={() => {
                void window.rw.clipboard.writeText({ text: setup.data.manual_key }).then(() => {
                  setCopied(true);
                });
              }}
            >
              {t('totp.copyKey')}
            </Button>
          </p>
          {copied && <Notice tone="info">{t('totp.copied')}</Notice>}
          {errors.form && <Notice tone="error">{errors.form}</Notice>}
          <Form onSubmit={submit}>
            <SixDigitField value={code} onChange={setCode} error={errors.field} />
            <Button type="submit" isPending={confirm.isPending}>
              {t('totp.confirm')}
            </Button>
          </Form>
        </>
      )}
      <CancelLogin />
    </>
  );
}

/** Second factor at login (E4.3): the current code, or a one-time recovery code. */
export function TotpVerifyStep() {
  const { t } = useTranslation('auth');
  const verify = useTotpVerify();
  const promote = useSession((s) => s.promote);
  const [useRecovery, setUseRecovery] = useState(false);
  const [value, setValue] = useState('');
  const [left, setLeft] = useState<number | null>(null);

  if (left !== null) {
    return (
      <>
        <h1>{t('totp.verifyTitle')}</h1>
        <Notice tone="info">{t('totp.fewLeft', { count: left })}</Notice>
        <Button onPress={promote}>{t('totp.continue')}</Button>
      </>
    );
  }

  const errors = codeErrors(verify.error);
  const submit = (event: SyntheticEvent): void => {
    event.preventDefault();
    verify.mutate(useRecovery ? { recovery_code: value } : { code: value }, {
      onSuccess: ({ recovery_codes_left }) => {
        if (recovery_codes_left <= FEW_RECOVERY_CODES) setLeft(recovery_codes_left);
        else promote();
      },
    });
  };

  return (
    <>
      <h1>{t('totp.verifyTitle')}</h1>
      <p>{t('totp.verifyIntro')}</p>
      <p>
        <ToggleButton
          isSelected={useRecovery}
          onChange={(selected) => {
            setUseRecovery(selected);
            setValue('');
            verify.reset();
          }}
        >
          {t('totp.useRecovery')}
        </ToggleButton>
      </p>
      {errors.form && <Notice tone="error">{errors.form}</Notice>}
      <Form onSubmit={submit}>
        {useRecovery ? (
          <FormField
            label={t('totp.recoveryCode')}
            description={t('totp.recoveryHint')}
            autoComplete="off"
            isRequired
            value={value}
            onChange={setValue}
            error={errors.field}
          />
        ) : (
          <SixDigitField value={value} onChange={setValue} error={errors.field} />
        )}
        <Button type="submit" isPending={verify.isPending}>
          {t('totp.verify')}
        </Button>
      </Form>
      <CancelLogin />
    </>
  );
}
