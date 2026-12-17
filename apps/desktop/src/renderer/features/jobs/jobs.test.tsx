// @vitest-environment jsdom
import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeAll, expect, it, vi } from 'vitest';
import { initI18n } from '../../i18n';
import { fakeEngine, json, loginAs, renderAt } from '../../testing/fakeEngine';

beforeAll(async () => {
  await initI18n();
});

it('MP3 allows speech only and never sends reporter IDs', async () => {
  loginAs('EDITOR');
  const engine = fakeEngine({
    'GET /reporters': () => json([{ id: 1, display_name: 'Test', photo_count: 1 }]),
    'POST /media/probe': () =>
      json({
        info: {
          container: 'mp3',
          duration_ms: 2000,
          size_bytes: 32000,
          video: null,
          audio: { codec: 'mp3', sample_rate: 44100, channels: 2 },
        },
        issues: [],
      }),
    'POST /jobs': () =>
      json({ id: 1, status: 'QUEUED', created_at: '2026-12-17T10:00:00Z', warnings: [] }, 201),
  });
  vi.spyOn(window.rw.dialog, 'openFile').mockResolvedValue({ path: 'C:/test.mp3' });
  await renderAt('/jobs');
  await userEvent.click(await screen.findByRole('button', { name: 'Wybierz plik…' }));
  const speech = await screen.findByLabelText('Zagłusz dane wrażliwe w mowie');
  expect(screen.queryByLabelText('Rozmyj twarze')).toBeNull();
  const start = screen.getByRole('button', { name: 'Rozpocznij przetwarzanie' });
  await userEvent.click(speech);
  expect(start).toBeDisabled();
  await userEvent.click(speech);
  await userEvent.click(start);
  await waitFor(() => {
    expect(
      engine.requests.find((request) => request.path === '/jobs' && request.method === 'POST')
        ?.body,
    ).toEqual({
      path: 'C:/test.mp3',
      settings: { faces: false, audio_pii: true, language: 'auto', reporter_ids: [] },
    });
  });
});

it('operators can read the registry but cannot change photos', async () => {
  loginAs('OPERATOR');
  fakeEngine({ 'GET /reporters': () => json([{ id: 1, display_name: 'Test', photo_count: 1 }]) });
  await renderAt('/reporters');
  expect(await screen.findByText('Gotowy')).toBeVisible();
  expect(screen.queryByText('Dodaj zdjęcie')).toBeNull();
  expect(screen.queryByText('Dodaj reportera')).toBeNull();
});
