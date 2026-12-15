import { createContext, useContext } from 'react';

export interface ToastOptions {
  /** Offers Undo for 10 seconds; the toast closes when it is used. */
  undo?: () => unknown | Promise<unknown>;
  /** A link inside the app ("Open Data Lens"). */
  link?: { label: string; to: string };
  tone?: 'info' | 'error';
  /** A button inside the toast ("Reload" on a version conflict). The toast closes when it is used. */
  action?: { label: string; run: () => unknown | Promise<unknown> };
}

export interface ToastApi {
  show(text: string, opts?: ToastOptions): void;
  /** An error's message (a `DataError` maps to its sentence), as an error toast. */
  error(e: unknown): void;
}

export const ToastContext = createContext<ToastApi | null>(null);

export const UNDO_MS = 10_000;
export const TOAST_MS = 4_000;

export function useToast(): ToastApi {
  const t = useContext(ToastContext);
  if (!t) throw new Error('useToast outside <ToastProvider>.');
  return t;
}
