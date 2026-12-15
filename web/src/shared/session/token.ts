/**
 * The access token, in memory only: a reload asks Brain's refresh cookie for a new one (`session.ts`). Nothing is
 * written to storage, so there is no token on disk for another script on the page to find.
 */
let token: string | null = null;
let expiresAt: number | null = null;

type Listener = () => void;
const listeners = new Set<Listener>();

export const getToken = (): string | null => token;
export const getTokenExpiry = (): number | null => (token ? expiresAt : null);

export function onTokenChanged(listener: Listener): () => void {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

export interface Claims {
  sub?: string;
  name?: string;
  exp?: number;
}

/** The claims in a JWT, read for display only. The server decides what the token allows. */
export function claimsOf(jwt: string | null): Claims | null {
  const payload = jwt?.split('.')[1];
  if (!payload) return null;
  try {
    const base64 = payload.replace(/-/g, '+').replace(/_/g, '/');
    const json = JSON.parse(atob(base64.padEnd(base64.length + ((4 - (base64.length % 4)) % 4), '='))) as Record<string, unknown>;
    return {
      sub: typeof json.sub === 'string' ? json.sub : undefined,
      name: typeof json.name === 'string' ? json.name : undefined,
      exp: typeof json.exp === 'number' && Number.isFinite(json.exp) ? json.exp : undefined,
    };
  } catch {
    return null;
  }
}

/** `expiresIn` is Brain's `expires_in` in seconds; without it the token's own `exp` is read. */
export function setToken(access: string, expiresIn?: number | null): void {
  token = access;
  const exp = claimsOf(access)?.exp;
  expiresAt = expiresIn && expiresIn > 0 ? Date.now() + expiresIn * 1000 : exp ? exp * 1000 : null;
  listeners.forEach((l) => l());
}

export function clearToken(): void {
  token = null;
  expiresAt = null;
  listeners.forEach((l) => l());
}
