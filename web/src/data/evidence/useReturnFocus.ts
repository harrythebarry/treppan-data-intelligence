import { useCallback, useRef } from 'react';

/**
 * Focus return for a panel that is mounted only while open (the sheets on the Evidence pages): `remember()` when it
 * opens keeps the element that had focus (its trigger), `restore()` when it closes puts focus back there once the
 * panel has gone. Without it, focus falls to <body> and a keyboard user loses their place.
 */
export function useReturnFocus() {
  const el = useRef<HTMLElement | null>(null);
  const remember = useCallback(() => {
    el.current = document.activeElement instanceof HTMLElement && document.activeElement !== document.body ? document.activeElement : null;
  }, []);
  const restore = useCallback((fallback?: () => HTMLElement | null) => {
    const target = el.current;
    el.current = null;
    /* After the dialog's own unmount handling (Radix restores on a timeout), so ours is the last word. */
    requestAnimationFrame(() =>
      setTimeout(() => {
        const to = target?.isConnected ? target : (fallback?.() ?? null);
        to?.focus();
      }, 0),
    );
  }, []);
  return { remember, restore };
}
