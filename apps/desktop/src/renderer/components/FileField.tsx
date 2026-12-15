import { useId, useState } from 'react';
import { Button } from 'react-aria-components';
import { useTranslation } from 'react-i18next';

import type { FileKind } from '../../shared/ipc';

export interface FileFieldProps {
  /** Translated label text. */
  label: string;
  /** Which formats the native dialog offers (extensions are decided by the main process). */
  kind: FileKind;
  /** The chosen absolute path, or null. */
  value: string | null;
  onChange: (path: string) => void;
  /** Translated error message. */
  error?: string | undefined;
}

/**
 * Shows the chosen path and opens the native "open file" dialog through the preload bridge.
 * Cancelling the dialog keeps the current value.
 */
export function FileField({ label, kind, value, onChange, error }: FileFieldProps) {
  const { t } = useTranslation('components');
  const id = useId();
  const [isPending, setPending] = useState(false);
  const labelId = `${id}-label`;
  const pathId = `${id}-path`;
  const errorId = `${id}-error`;
  const hasError = error !== undefined && error !== '';

  const choose = async (): Promise<void> => {
    setPending(true);
    try {
      const result = await window.rw.dialog.openFile({
        kind,
        title: t('fileField.dialogTitle'),
        filterName: t(`fileField.filters.${kind}`),
      });
      if (result) onChange(result.path);
    } finally {
      setPending(false);
    }
  };

  return (
    <div role="group" aria-labelledby={labelId} className="field">
      <span id={labelId}>{label}</span>
      <output id={pathId} className="file-path">
        {value ?? t('fileField.none')}
      </output>
      <Button
        aria-describedby={hasError ? `${pathId} ${errorId}` : pathId}
        isDisabled={isPending}
        onPress={() =>
          void choose().catch(() => {
            // Only reachable through a bug in the IPC contract; the error may carry a path, so
            // log a fixed message instead (AGENTS.md §6.4).
            console.error('dialog:open-file failed');
          })
        }
      >
        {t('fileField.choose')}
      </Button>
      {hasError && (
        <span id={errorId} className="field-error">
          {error}
        </span>
      )}
    </div>
  );
}
