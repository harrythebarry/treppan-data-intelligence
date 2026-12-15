import { useCallback, useMemo, useState, type ReactNode } from 'react';
import * as rules from '../../features/data/access';
import { isDataError } from '../../features/data/errors';
import type { PersonaId } from '../../features/data/types';
import { useResource } from '../../features/data/useResource';
import { useAuthSession } from '../../shared/session';
import { useRepos } from '../context';
import { keepPreview, personaForUser, storedPreview } from './initialPersona';
import { PersonaContext, type PersonaValue } from './usePersona';

/**
 * Loads the access of the persona the app is drawn as, and offers "Preview as".
 * On the mocks the persona is always chosen (from the demo account, or "Preview as"); on a backend the server says
 * who the person is until they preview someone (data administrators and the CFO only). Choosing their own role, or a
 * preview the server refuses (a role that is gone, a right they lost), returns to their own access.
 */
export function PersonaProvider({ children }: { children: ReactNode }) {
  const repos = useRepos();
  const user = useAuthSession();
  const mocks = repos.kind === 'mock';
  const [chosen, setChosen] = useState<PersonaId | null>(() => {
    const first = storedPreview(user?.id, !mocks) ?? (mocks ? personaForUser(user) : null);
    /* Told before the first read (nothing is on screen yet to revalidate). */
    if (first) repos.setPreviewAs(first);
    return first;
  });

  const preview = useCallback(
    (p: PersonaId | null) => {
      /* Told first, so every read that follows (and the revalidation it triggers) answers as `p`. */
      repos.setPreviewAs(p);
      setChosen(p);
      keepPreview(user?.id, p);
    },
    [repos, user?.id],
  );

  const access = useResource(`access:me:${chosen ?? 'self'}`, async () => {
    try {
      return await repos.access.me();
    } catch (e) {
      /* A kept preview the server no longer allows would lock the person out of their own access. */
      if (!mocks && chosen !== null && (isDataError(e, 'forbidden') || isDataError(e, 'not_found'))) preview(null);
      throw e;
    }
  });
  const { error: accessLoadError, reload: reloadAccessData } = access;
  const personas = useResource('access:personas', () => repos.access.personas());
  const persona: PersonaId = chosen ?? access.data?.persona ?? personaForUser(user);
  const ownRole = access.data?.ownRole ?? null;
  const setPersona = useCallback((p: PersonaId) => preview(!mocks && p === ownRole ? null : p), [preview, mocks, ownRole]);

  const value = useMemo<PersonaValue>(() => {
    const a = access.data ?? null;
    return {
      persona,
      setPersona,
      endPreview: () => preview(null),
      personas: personas.data ?? [],
      /* Still true while previewing a role without Admin: it is the way back. */
      canPreview: mocks || !!a?.role.parts.admin || !!a?.previewing,
      access: a,
      accessError: a ? null : accessLoadError,
      reloadAccess: () => void reloadAccessData(),
      me: a?.person ?? null,
      sees: (kpi, slice) => (a ? rules.sees(a, kpi, slice) : false),
      canExport: (kpi) => (a ? rules.canExport(a, kpi) : false),
      can: (part) => (a ? rules.can(a, part) : false),
      mayUse: (module) => (a ? rules.mayUseModule(a, module) : false),
      isAdmin: !!a?.role.parts.admin,
    };
  }, [access.data, accessLoadError, reloadAccessData, persona, personas.data, setPersona, preview, mocks]);

  return <PersonaContext.Provider value={value}>{children}</PersonaContext.Provider>;
}
