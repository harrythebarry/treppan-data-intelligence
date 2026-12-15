/**
 * Reads for Data screens. `useDataResource` is `useResource` with the key scoped to the persona the app is drawn as,
 * so "Preview as" never shows one persona's cached answer to another.
 *
 *   const { boards } = useRepos();
 *   const list = useDataResource('boards', () => boards.list());
 */
import { useCallback, useMemo } from 'react';
import type { Id, Person } from '../features/data/types';
import { useResource, type Resource } from '../features/data/useResource';
import { useRepos } from './context';
import { usePersona } from './persona/usePersona';

export function useDataResource<T>(key: string | null, load: () => Promise<T>, opts?: { maxAge?: number }): Resource<T> {
  const { persona } = usePersona();
  return useResource(key === null ? null : `${persona}|${key}`, load, opts);
}

/** People, and a name for an id (the id itself until they load). */
export function usePeople(): { people: Person[]; nameOf: (id: Id) => string; personOf: (id: Id) => Person | undefined } {
  const { access } = useRepos();
  const r = useResource('people', () => access.people(), { maxAge: 5 * 60_000 });
  const people = useMemo(() => r.data ?? [], [r.data]);
  const personOf = useCallback((id: Id) => people.find((p) => p.id === id), [people]);
  const nameOf = useCallback((id: Id) => personOf(id)?.name ?? id, [personOf]);
  return { people, nameOf, personOf };
}

/** Downloads text as a file (an export). */
export function download(filename: string, mime: string, content: string): void {
  const url = URL.createObjectURL(new Blob([content], { type: mime }));
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1_000);
}
