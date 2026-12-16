import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

export default defineConfig({
  plugins: [react()],
  test: {
    globals: true,
    include: ['src/**/*.test.{ts,tsx}'],
    // Renderer tests opt into jsdom with a `// @vitest-environment jsdom` docblock.
    environment: 'node',
    setupFiles: ['./vitest.setup.ts', './src/renderer/test-setup.ts'],
    // Files run in parallel next to tests that spawn real engines; under that load a rendered
    // flow can take seconds. Timeouts bound hangs, they don't measure speed.
    testTimeout: 20_000,
  },
});
