/**
 * One sign-in, Brain's. In production this app is on Brain's origin and holds no credentials of its own: the httpOnly
 * `brain_refresh` cookie is traded for a short access token (`POST <api>/api/v1/auth/refresh`, as Brain's own client
 * does), kept in memory, renewed shortly before it runs out and once more when a call comes back 401.
 * When there is no session or Brain refuses it, `onSessionEnded` fires and the shell sends the person to sign in.
 * Signing out of Brain expires the cookie, so the next renewal (ahead of expiry, or when the tab is shown again) is
 * refused and this app ends its session too.
 */
import { env } from '../config/env';
import { claimsOf, clearToken, getToken, getTokenExpiry, onTokenChanged, setToken } from './token';

export const REFRESH_PATH = '/api/v1/auth/refresh';

export interface SessionUser {
  id: string;
  name: string;
  /** Brain's role name where the token carries one; the Data app decides access from the server, not from this. */
  role?: string;
}

export type SessionStatus = 'unknown' | 'in' | 'out';
export interface SessionSnapshot {
  status: SessionStatus;
  user: SessionUser | null;
}

type Fetcher = (input: string, init?: RequestInit) => Promise<Response>;
let fetcher: Fetcher = (input, init) => fetch(input, init);
/** Tests give the session a hand-written fetch. */
export function setSessionFetcher(f: Fetcher | null): void {
  fetcher = f ?? ((input, init) => fetch(input, init));
}

let snapshot: SessionSnapshot = { status: 'unknown', user: null };
const subscribers = new Set<() => void>();
const endedListeners = new Set<(reason?: string) => void>();

export const getSessionSnapshot = (): SessionSnapshot => snapshot;
export function subscribeSession(listener: () => void): () => void {
  subscribers.add(listener);
  return () => void subscribers.delete(listener);
}
function publish(next: SessionSnapshot): void {
  snapshot = next;
  subscribers.forEach((l) => l());
}

function userOf(token: string): SessionUser | null {
  const c = claimsOf(token);
  return c?.sub ? { id: c.sub, name: c.name ?? '' } : null;
}

/** Told when the server has refused the session for good (no renewal is left to try). */
export function onSessionEnded(listener: (reason?: string) => void): () => void {
  endedListeners.add(listener);
  return () => void endedListeners.delete(listener);
}

/** The session is over: tokens cleared, listeners told, the shell shows sign-in. */
export function endSession(reason?: string): void {
  clearToken();
  publish({ status: 'out', user: null });
  endedListeners.forEach((l) => l(reason));
}

/** A reset for tests. */
export function resetSession(): void {
  clearToken();
  renewing = null;
  stopRenewTimer();
  publish({ status: 'unknown', user: null });
}

/** A pair from Brain's refresh or from devbrain's development sign-in. */
export function acceptTokens(pair: { access_token?: string; expires_in?: number }): boolean {
  if (!pair.access_token) return false;
  setToken(pair.access_token, pair.expires_in ?? null);
  publish({ status: 'in', user: userOf(pair.access_token) });
  return true;
}

let renewing: Promise<boolean> | null = null;

/**
 * Trade the refresh cookie for a new access token. Resolves true when a request refused with `stale` is worth sending
 * again: renewed now, or already renewed by another call since `stale` was sent. One renewal at a time. A 401 from Brain
 * ends the session; an unreachable Brain keeps it for the next try.
 */
export function renewSession(stale: string | null = getToken()): Promise<boolean> {
  const current = getToken();
  if (current && current !== stale) return Promise.resolve(true);
  if (!renewing) {
    renewing = (async () => {
      try {
        const response = await fetcher(`${env.apiBaseUrl}${REFRESH_PATH}`, {
          method: 'POST',
          credentials: 'include',
          headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
          body: '{}',
        });
        if (response.status === 401) {
          endSession();
          return false;
        }
        if (!response.ok) return false;
        return acceptTokens((await response.json()) as { access_token?: string; expires_in?: number });
      } catch {
        return false;
      }
    })().finally(() => {
      renewing = null;
    });
  }
  return renewing;
}

/** A tab with no token yet: ask the cookie. False (and `out`) when there is none or it is refused or Brain is down. */
export async function restoreSession(): Promise<boolean> {
  const ok = await renewSession(null);
  if (!ok && getSessionSnapshot().status !== 'out') publish({ status: 'out', user: null });
  return ok;
}

/* --- Renewing ahead of expiry ---------------------------------------------------------------------------------- */

const RENEW_AHEAD_MS = 20_000;
export const RENEW_RETRY_MS = 10_000;
let timer: ReturnType<typeof setTimeout> | null = null;

function stopRenewTimer(): void {
  if (timer) clearTimeout(timer);
  timer = null;
}

/** When to renew, in ms from now: shortly before expiry (a quarter of what is left, at most 20 s). */
export function renewalDelay(expiresAt: number | null, now = Date.now()): number | null {
  if (!expiresAt) return null;
  const left = expiresAt - now;
  if (left <= 0) return 0;
  return left - Math.min(RENEW_AHEAD_MS, left / 4);
}

function arm(): void {
  stopRenewTimer();
  if (!getToken()) return;
  const delay = renewalDelay(getTokenExpiry());
  if (delay === null) return;
  timer = setTimeout(() => void renewAhead(), delay);
}

async function renewAhead(): Promise<void> {
  timer = null;
  const ok = await renewSession(getToken());
  if (ok || !getToken()) return;
  timer = setTimeout(() => void renewAhead(), RENEW_RETRY_MS);
}

onTokenChanged(arm);
if (typeof document !== 'undefined') {
  /* A sleeping machine runs no timers; and a person who signed out of Brain in another tab is found out the moment
     this one is shown again. */
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible' && getSessionSnapshot().status === 'in') void renewAhead();
  });
}

/** Where an unsigned-in person goes: Brain's sign-in, told which Data page to come back to. */
export function signInUrl(returnTo: string, loginUrl: string = env.loginUrl): string {
  const safe = returnTo.startsWith('/') && !returnTo.startsWith('//') ? returnTo : '/data';
  return `${loginUrl}${loginUrl.includes('?') ? '&' : '?'}return=${encodeURIComponent(safe)}`;
}
