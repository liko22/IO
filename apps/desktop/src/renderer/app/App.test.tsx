// @vitest-environment jsdom
import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeAll, beforeEach, expect, it, vi } from 'vitest';

import type { EngineStatus } from '../../shared/ipc';
import { initI18n } from '../i18n';
import { App } from './App';

let emit: (status: EngineStatus) => void = () => undefined;
const retry = vi.fn().mockResolvedValue(undefined);
const READY: EngineStatus = {
  state: 'ready',
  baseUrl: 'http://127.0.0.1:5555',
  token: 't'.repeat(43),
  pid: 42,
};

beforeAll(async () => {
  await initI18n();
});

beforeEach(() => {
  retry.mockClear();
  window.location.hash = '';
  Object.defineProperty(window, 'rw', {
    configurable: true,
    value: {
      appInfo: vi.fn().mockResolvedValue({ version: '1.2.3', platform: 'win32' }),
      engine: {
        status: vi.fn().mockResolvedValue({ state: 'starting' }),
        onStatus: (listener: (s: EngineStatus) => void) => {
          emit = listener;
          return () => undefined;
        },
        retry,
      },
    },
  });
  vi.stubGlobal(
    'fetch',
    vi
      .fn()
      .mockResolvedValue(
        new Response(JSON.stringify({ status: 'ok', version: '0.1.0' }), { status: 200 }),
      ),
  );
});

it('shows the starting state, then the login screen once the engine is ready', async () => {
  render(<App />);
  expect(await screen.findByRole('status')).toHaveTextContent('Uruchamianie silnika');

  act(() => {
    emit(READY);
  });
  expect(await screen.findByRole('heading', { name: 'Logowanie' })).toBeInTheDocument();
  expect(window.location.hash).toBe('#/login');
  expect(await screen.findByText('Wersja 1.2.3')).toBeInTheDocument();
  expect(
    await screen.findByText('Silnik przetwarzania działa (wersja 0.1.0).'),
  ).toBeInTheDocument();
  expect(fetch).toHaveBeenCalledWith(
    'http://127.0.0.1:5555/health',
    expect.objectContaining({
      headers: expect.objectContaining({ Authorization: `Bearer ${'t'.repeat(43)}` }) as unknown,
    }),
  );
});

it('shows a Polish error with a retry button when the engine failed', async () => {
  render(<App />);
  act(() => {
    emit({ state: 'failed', code: 'ENGINE_CRASHED' });
  });
  expect(await screen.findByRole('alert')).toHaveTextContent('przestał działać');
  await userEvent.click(screen.getByRole('button', { name: 'Spróbuj ponownie' }));
  expect(retry).toHaveBeenCalledOnce();
});
