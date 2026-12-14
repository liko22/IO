import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './e2e',
  timeout: 60_000,
  workers: 1, // one Electron instance at a time
  reporter: [['list']],
});
