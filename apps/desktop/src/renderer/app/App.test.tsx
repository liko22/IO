// @vitest-environment jsdom
import { render, screen } from '@testing-library/react';
import { beforeAll, expect, it, vi } from 'vitest';

import { initI18n } from '../i18n';
import { App } from './App';

beforeAll(async () => {
  await initI18n();
  Object.defineProperty(window, 'rw', {
    value: { appInfo: vi.fn().mockResolvedValue({ version: '1.2.3', platform: 'win32' }) },
  });
});

it('renders the Polish placeholder with the app version from the preload bridge', async () => {
  render(<App />);
  expect(screen.getByRole('heading', { level: 1, name: 'RW Anonimizator' })).toBeInTheDocument();
  expect(await screen.findByText('Wersja 1.2.3')).toBeInTheDocument();
});
