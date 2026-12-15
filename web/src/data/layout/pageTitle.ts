/**
 * The page's name in the top bar's crumb and the document title. A module page calls `usePageTitle('Templates')`.
 * Names only: never a figure (architecture 3.2).
 */
import { createContext, useContext, useEffect } from 'react';

export const PageTitleContext = createContext<(title: string | null) => void>(() => undefined);

export function usePageTitle(title: string | null | undefined): void {
  const set = useContext(PageTitleContext);
  useEffect(() => {
    set(title ?? null);
    return () => set(null);
  }, [set, title]);
}
