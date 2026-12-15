import { useSyncExternalStore } from 'react';
import { getSessionSnapshot, subscribeSession, type SessionSnapshot, type SessionUser } from './session';

const SERVER: SessionSnapshot = { status: 'unknown', user: null };

export function useSession(): SessionSnapshot {
  return useSyncExternalStore(subscribeSession, getSessionSnapshot, () => SERVER);
}

/** Who is signed in (null on the mocks, before sign-in, or after it ends). */
export function useAuthSession(): SessionUser | null {
  return useSession().user;
}
