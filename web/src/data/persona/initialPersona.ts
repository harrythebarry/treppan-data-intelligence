import type { SessionUser } from '../../shared/session';
import { PERSONA_IDS, type PersonaId } from '../../features/data/types';

const KEY = 'di-preview';

/** The persona the mocks start as, by Brain role where the session names one; the CFO otherwise. On a backend the
 *  server says who the person is (`access.me`). */
export function personaForUser(user: Pick<SessionUser, 'id' | 'role'> | null): PersonaId {
  if (user?.role === 'ceo') return 'ceo';
  if (user?.role === 'employee') return 'emp';
  return 'cfo';
}

/** The "Preview as" choice kept for this person on this browser (a persona id only; never a figure). `anyRole`: on a
 *  backend every role is a persona, so any role id is kept (the server answers 404 for one that is gone). */
export function storedPreview(userId: string | undefined, anyRole = false): PersonaId | null {
  try {
    const raw = localStorage.getItem(KEY);
    if (!raw) return null;
    const v = JSON.parse(raw) as { user?: string; persona?: string };
    const fits = (PERSONA_IDS as readonly string[]).includes(v.persona ?? '') || (anyRole && /^[\w-]{1,60}$/.test(v.persona ?? ''));
    return v.user === (userId ?? '') && fits ? (v.persona as PersonaId) : null;
  } catch {
    return null;
  }
}

/** Keeps the choice; null forgets it (back to the person's own access). */
export function keepPreview(userId: string | undefined, persona: PersonaId | null): void {
  try {
    if (persona === null) localStorage.removeItem(KEY);
    else localStorage.setItem(KEY, JSON.stringify({ user: userId ?? '', persona }));
  } catch {
    /* storage blocked: the choice lasts this page only */
  }
}
