import { defineConfig } from '@playwright/test';
import { web } from './e2e/support/lane';

/**
 * The acceptance suite: one file per milestone, walked in order on one stack (M2 moves the active load, which M3 and M4
 * then read), then who is refused, then every page at phone and desk width in both themes.
 *
 *   npx playwright test                              a fresh copy of the sample database, its own ports, and down again
 *   E2E_BASE_URL=http://localhost:5211 npx playwright test m3     a stack that is already running
 *   E2E_KEEP=1 npx playwright test                   leave the stack up afterwards
 *
 * Nothing here calls a model or sends anything: the lane has no model keys and devbrain only logs what it would deliver.
 * Uses the installed Chrome, so no browser is downloaded.
 */
export default defineConfig({
  testDir: './e2e',
  outputDir: './e2e/.output/tests',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 120_000,
  expect: { timeout: 15_000 },
  globalSetup: './e2e/support/up.ts',
  globalTeardown: './e2e/support/down.ts',
  reporter: [['list'], ['./e2e/support/report.ts']],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? web,
    channel: 'chrome',
    viewport: { width: 1440, height: 900 },
    actionTimeout: 15_000,
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
  },
});
