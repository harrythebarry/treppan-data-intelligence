import { describe, expect, it } from 'vitest';
import { readEnv } from './env';

describe('the app environment', () => {
  it('turns the mocks on only for VITE_DATA_MOCKS=1, never because the API base is empty', () => {
    expect(readEnv({}).mocks).toBe(false);
    expect(readEnv({ VITE_API_BASE_URL: '' }).mocks).toBe(false);
    expect(readEnv({ VITE_DATA_MOCKS: 'true' }).mocks).toBe(false);
    expect(readEnv({ VITE_DATA_MOCKS: '1' }).mocks).toBe(true);
  });

  it('keeps the API base as an origin without a trailing slash, empty for the page’s own', () => {
    expect(readEnv({}).apiBaseUrl).toBe('');
    expect(readEnv({ VITE_API_BASE_URL: 'https://brain.example/' }).apiBaseUrl).toBe('https://brain.example');
  });

  it('defaults Brain’s sign-in to /login', () => {
    expect(readEnv({}).loginUrl).toBe('/login');
    expect(readEnv({ VITE_BRAIN_LOGIN_URL: '/signin' }).loginUrl).toBe('/signin');
  });
});
