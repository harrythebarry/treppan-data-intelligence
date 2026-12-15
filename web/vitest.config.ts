import { defineConfig } from 'vitest/config';

/* Which tests run where is vitest.workspace.ts. The mocks switch and the API base are forced empty so a run reads the
   same on every machine; tests about them pass what they need in. */
export default defineConfig({
  esbuild: { jsx: 'automatic' },
  test: { env: { VITE_API_BASE_URL: '', VITE_DATA_MOCKS: '' } },
});
