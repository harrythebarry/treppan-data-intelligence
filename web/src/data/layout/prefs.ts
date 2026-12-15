/**
 * The Data app's own display preferences, per browser: theme (`di-theme`, default dark) and the sidebar
 * (`di-side`: "full" or "min", default full). Storage can be blocked; the app then works without remembering.
 */
import { useCallback, useEffect, useState } from 'react';

export type DataTheme = 'light' | 'dark';
export type SideState = 'full' | 'min';

export const THEME_KEY = 'di-theme';
export const SIDE_KEY = 'di-side';

function read(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}
function write(key: string, value: string): void {
  try {
    localStorage.setItem(key, value);
  } catch {
    /* storage blocked */
  }
}

export const readTheme = (): DataTheme => (read(THEME_KEY) === 'light' ? 'light' : 'dark');
export const readSide = (): SideState => (read(SIDE_KEY) === 'min' ? 'min' : 'full');

export function useDataTheme(): [DataTheme, (t: DataTheme) => void] {
  const [theme, setTheme] = useState<DataTheme>(readTheme);
  const set = useCallback((t: DataTheme) => {
    setTheme(t);
    write(THEME_KEY, t);
  }, []);
  return [theme, set];
}

/** Whether a key press is typing (an input, a text area, a select, or editable content). */
export function isTyping(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null;
  if (!el || typeof el.tagName !== 'string') return false;
  return el.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName);
}

/** The sidebar's state, toggled by its button and by "[" (when not typing). */
export function useSideState(): [SideState, () => void] {
  const [side, setSide] = useState<SideState>(readSide);
  const toggle = useCallback(() => {
    setSide((s) => {
      const next: SideState = s === 'min' ? 'full' : 'min';
      write(SIDE_KEY, next);
      return next;
    });
  }, []);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== '[' || e.metaKey || e.ctrlKey || e.altKey || isTyping(e.target)) return;
      e.preventDefault();
      toggle();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [toggle]);
  return [side, toggle];
}
