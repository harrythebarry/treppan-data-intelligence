import { createContext, useContext } from 'react';

export interface ConfirmOptions {
  title: string;
  /** What happens, in a sentence. */
  body: string;
  /** What will be lost, named one by one ("3 widgets", "its open signals close as Lens removed"). */
  lost?: string[];
  confirmLabel: string;
  /** Destructive: the confirm button is red. Default true. */
  danger?: boolean;
}

export const ConfirmContext = createContext<((opts: ConfirmOptions) => Promise<boolean>) | null>(null);

/** `const confirm = useConfirm(); if (await confirm({...})) ...`: resolves true when the person confirms. */
export function useConfirm(): (opts: ConfirmOptions) => Promise<boolean> {
  const c = useContext(ConfirmContext);
  if (!c) throw new Error('useConfirm outside <ConfirmProvider>.');
  return c;
}
