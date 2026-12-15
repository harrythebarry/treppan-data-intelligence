/**
 * The app's environment. Read once; tests that need other values call `readEnv` with their own.
 *
 * - `VITE_API_BASE_URL`: an origin put before every API path. Empty (the default) means the page's own origin, which is
 *   how it runs in production (Brain's origin) and in development (Vite proxies `/brain` and `/api` to devbrain).
 * - `VITE_DATA_MOCKS=1`: the in-memory sample data, on purpose (tests, design work). Nothing else turns the mocks on:
 *   an empty API base does not, so demo data never stands in for a real API silently.
 * - `VITE_BRAIN_LOGIN_URL`: where an unsigned-in person is sent (Brain's sign-in page).
 */
export interface AppEnv {
  /** Origin put before every API path ('' = this page's origin). */
  apiBaseUrl: string;
  /** The sample data, switched on deliberately. */
  mocks: boolean;
  /** Brain's sign-in page; the page to come back to is added as `?return=`. */
  loginUrl: string;
}

type Raw = Record<string, string | boolean | undefined>;

export function readEnv(raw: Raw): AppEnv {
  const text = (v: string | boolean | undefined): string => (typeof v === 'string' ? v.trim() : '');
  return {
    apiBaseUrl: text(raw.VITE_API_BASE_URL).replace(/\/+$/, ''),
    mocks: text(raw.VITE_DATA_MOCKS) === '1',
    loginUrl: text(raw.VITE_BRAIN_LOGIN_URL) || '/login',
  };
}

export const env: AppEnv = readEnv(import.meta.env as unknown as Raw);
