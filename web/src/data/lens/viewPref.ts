import { useCallback, useState } from 'react';

export type LensView = 'cards' | 'table';
const KEY = 'di-lens-view';

/** Cards or table on the Lenses page, remembered in this browser (a convenience only; storage may be unavailable). */
export function useLensView(): [LensView, (v: LensView) => void] {
  const [view, setView] = useState<LensView>(() => {
    try {
      return localStorage.getItem(KEY) === 'table' ? 'table' : 'cards';
    } catch {
      return 'cards';
    }
  });
  const set = useCallback((v: LensView) => {
    setView(v);
    try {
      localStorage.setItem(KEY, v);
    } catch {
      /* storage blocked: the choice lasts this visit */
    }
  }, []);
  return [view, set];
}
