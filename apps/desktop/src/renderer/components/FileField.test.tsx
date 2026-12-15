// @vitest-environment jsdom
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeAll, beforeEach, expect, it, vi } from 'vitest';

import type { OpenFileResult } from '../../shared/ipc';
import { initI18n } from '../i18n';
import { FileField } from './FileField';

const openFile = vi.fn<(req: unknown) => Promise<OpenFileResult>>();

beforeAll(async () => {
  await initI18n();
});

beforeEach(() => {
  openFile.mockReset();
  Object.defineProperty(window, 'rw', { configurable: true, value: { dialog: { openFile } } });
});

const PATH = 'C:\\Users\\Zażółć\\Pulpit\\wywiad.mp4';

it('shows "no file" and asks main for the media dialog with Polish labels', async () => {
  openFile.mockResolvedValue({ path: PATH });
  const onChange = vi.fn();
  render(<FileField label="Plik wejściowy" kind="media" value={null} onChange={onChange} />);

  expect(screen.getByRole('group', { name: 'Plik wejściowy' })).toBeInTheDocument();
  const button = screen.getByRole('button', { name: 'Wybierz plik…' });
  expect(button).toHaveAccessibleDescription('Nie wybrano pliku');

  await userEvent.click(button);
  expect(openFile).toHaveBeenCalledWith({
    kind: 'media',
    title: 'Wybierz plik',
    filterName: 'Pliki wideo i audio (MP4, MOV, MP3)',
  });
  expect(onChange).toHaveBeenCalledWith(PATH);
});

it('shows the chosen path', () => {
  render(<FileField label="Zdjęcie" kind="image" value={PATH} onChange={vi.fn()} />);
  expect(screen.getByRole('button', { name: 'Wybierz plik…' })).toHaveAccessibleDescription(PATH);
});

it('keeps the value when the dialog is cancelled', async () => {
  openFile.mockResolvedValue(null);
  const onChange = vi.fn();
  render(<FileField label="Plik" kind="media" value={PATH} onChange={onChange} />);
  await userEvent.click(screen.getByRole('button', { name: 'Wybierz plik…' }));
  expect(openFile).toHaveBeenCalledOnce();
  expect(onChange).not.toHaveBeenCalled();
  expect(screen.getByText(PATH)).toBeInTheDocument();
});

it('is disabled while the dialog is open, and re-enabled even if IPC fails', async () => {
  let reject: (e: Error) => void = () => undefined;
  openFile.mockReturnValue(
    new Promise((_resolve, rej) => {
      reject = rej;
    }),
  );
  const error = vi.spyOn(console, 'error').mockImplementation(() => undefined);
  render(<FileField label="Plik" kind="media" value={null} onChange={vi.fn()} />);
  const button = screen.getByRole('button', { name: 'Wybierz plik…' });
  await userEvent.click(button);
  expect(button).toBeDisabled();
  await userEvent.click(button);
  expect(openFile).toHaveBeenCalledOnce();

  reject(new Error('C:\\secret\\path.mp4'));
  await vi.waitFor(() => {
    expect(button).toBeEnabled();
  });
  expect(error).toHaveBeenCalledWith('dialog:open-file failed');
  error.mockRestore();
});

it('describes the button with the error', () => {
  render(
    <FileField label="Plik" kind="media" value={null} onChange={vi.fn()} error="Zły format." />,
  );
  expect(screen.getByRole('button', { name: 'Wybierz plik…' })).toHaveAccessibleDescription(
    'Nie wybrano pliku Zły format.',
  );
});
