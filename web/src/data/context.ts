/**
 * What every Data screen reaches through context: the repositories, and the root element that sheets, dialogs
 * and toasts portal into (so they sit inside `.di-app` and get its theme and tokens).
 */
import { createContext, useContext } from 'react';
import type { DataRepositories } from '../features/data/repositories';

export interface DataContextValue {
  repos: DataRepositories;
  /** The `.di-app` element; null before it mounts. */
  root: HTMLElement | null;
}

export const DataContext = createContext<DataContextValue | null>(null);

function useDataContext(): DataContextValue {
  const v = useContext(DataContext);
  if (!v) throw new Error('A Data screen was drawn outside <DataApp>.');
  return v;
}

/** The repositories: `const { boards, lens } = useRepos();`. */
export function useRepos(): DataRepositories {
  return useDataContext().repos;
}

/** Where overlays portal to (the app root). */
export function usePortalRoot(): HTMLElement | null {
  return useDataContext().root;
}
