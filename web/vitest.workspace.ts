import { defineWorkspace } from 'vitest/config';

export default defineWorkspace([
  { extends: './vitest.config.ts', test: { name: 'node', include: ['src/**/*.test.ts'], environment: 'node' } },
  {
    extends: './vitest.config.ts',
    test: {
      name: 'dom',
      include: ['src/**/*.test.tsx'],
      environment: 'jsdom',
      environmentOptions: { jsdom: { url: 'http://localhost/data/', pretendToBeVisual: true } },
    },
  },
]);
