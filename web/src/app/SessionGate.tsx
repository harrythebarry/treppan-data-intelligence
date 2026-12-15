/**
 * Holds the app until there is a session. Mocks mode (on purpose, `VITE_DATA_MOCKS=1`) needs none. Otherwise: ask
 * Brain's refresh cookie once; with no session, development shows devbrain's sign-in list and production sends the
 * person to Brain's sign-in with the page to come back to.
 */
import { lazy, Suspense, useEffect, type ReactNode } from 'react';
import { env } from '../shared/config/env';
import { restoreSession, signInUrl, useSession } from '../shared/session';

/* Behind `import.meta.env.DEV`, so the bundler drops the module (and its chunk) from a production build. */
const DevSignIn = import.meta.env.DEV ? lazy(() => import('./DevSignIn')) : null;

export function BootLoading({ text = 'Loading…' }: { text?: string }) {
  return (
    <main className="di-app di-boot" role="status" aria-live="polite">
      {text}
    </main>
  );
}

export function SessionGate({ children, mocks = env.mocks }: { children: ReactNode; mocks?: boolean }) {
  const { status } = useSession();

  useEffect(() => {
    if (!mocks && status === 'unknown') void restoreSession();
  }, [mocks, status]);

  useEffect(() => {
    if (!mocks && status === 'out' && !DevSignIn) window.location.assign(signInUrl(window.location.pathname + window.location.search));
  }, [mocks, status]);

  if (mocks || status === 'in') return <>{children}</>;
  if (status === 'unknown') return <BootLoading />;
  if (DevSignIn) {
    return (
      <Suspense fallback={<BootLoading />}>
        <DevSignIn />
      </Suspense>
    );
  }
  return <BootLoading text="Taking you to sign in…" />;
}
