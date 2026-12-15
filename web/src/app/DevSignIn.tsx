/**
 * Development sign-in: lists the people devbrain (port 8021) has seeded and signs in as the one chosen. It is reached
 * only through `import.meta.env.DEV` in `SessionGate`, so a production build does not contain it.
 *
 * devbrain contract (docs/contracts/brain-integration.md, to be confirmed by brain-bridge):
 *   GET  /brain/dev/people           -> [{ id, name, title? }]
 *   POST /brain/dev/sign-in {person} -> { access_token, expires_in }   (and sets the `brain_refresh` cookie)
 */
import { useEffect, useState } from 'react';
import { env } from '../shared/config/env';
import { acceptTokens } from '../shared/session';

interface DevPerson {
  id: string;
  name: string;
  title?: string;
}

export const DEV_PEOPLE_PATH = '/brain/dev/people';
export const DEV_SIGN_IN_PATH = '/brain/dev/sign-in';

export default function DevSignIn() {
  const [people, setPeople] = useState<DevPerson[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    fetch(`${env.apiBaseUrl}${DEV_PEOPLE_PATH}`, { credentials: 'include', headers: { Accept: 'application/json' } })
      .then((r) => (r.ok ? (r.json() as Promise<DevPerson[]>) : Promise.reject(new Error(`devbrain answered ${r.status}`))))
      .then((list) => live && setPeople(list))
      .catch(() => live && setError('devbrain is not running on port 8021, so there is nobody to sign in as. Start it with `make devbrain`.'));
    return () => {
      live = false;
    };
  }, []);

  async function signIn(person: DevPerson) {
    setError(null);
    try {
      const r = await fetch(`${env.apiBaseUrl}${DEV_SIGN_IN_PATH}`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify({ person: person.id }),
      });
      if (!r.ok || !acceptTokens((await r.json()) as { access_token?: string; expires_in?: number })) throw new Error(String(r.status));
    } catch {
      setError(`Could not sign in as ${person.name}.`);
    }
  }

  return (
    <main className="di-app di-devsign" aria-label="Development sign-in">
      <div className="di-devsign-card">
        <h1>Data Intelligence</h1>
        <p className="di-devsign-note">Development sign-in. People are devbrain’s seeded accounts. This screen is not part of a production build.</p>
        {error ? <p role="alert">{error}</p> : null}
        {people === null && !error ? <p>Loading people…</p> : null}
        <ul>
          {(people ?? []).map((p) => (
            <li key={p.id}>
              <button type="button" className="di-btn" onClick={() => void signIn(p)}>
                <b>{p.name}</b>
                {p.title ? <span> · {p.title}</span> : null}
              </button>
            </li>
          ))}
        </ul>
      </div>
    </main>
  );
}
