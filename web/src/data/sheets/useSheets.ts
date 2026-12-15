/**
 * The shared sheets, opened from anywhere: `const sheets = useSheets(); sheets.open({ type: 'alert', widget: id })`.
 * One sheet at a time; the host (`SheetHost`) draws it and wires it to the repositories.
 */
import { createContext, useContext } from 'react';
import type { AskContext, Filters, Id } from '../../features/data/types';

export type SheetRequest =
  /** Place a widget on a board. */
  | { type: 'addToDashboard'; widget: Id; /** The page's filters, kept when the person chooses to. */ filters?: Filters }
  /** Create an alert on a widget, or edit one (`alertId`). */
  | { type: 'alert'; widget: Id; alertId?: Id }
  /** Subscribe to the lens already watching the figure, or propose a new one. */
  | { type: 'lens'; widget: Id }
  /** Watch conversations about a widget, or edit a watch (`watchId`). */
  | { type: 'watch'; widget: Id; watchId?: Id }
  /** The evidence behind a figure. */
  | { type: 'evidence'; kpi: Id; slice?: string; widget?: Id }
  /** Raise a Brain task from a figure (optionally from a room, or from a signal on it). */
  | { type: 'raiseTask'; widget: Id; slice?: string; room?: Id; signal?: Id }
  /** Ask the data, with the page's context. `now`: the person already pressed Enter on the question. */
  | { type: 'ask'; question?: string; context?: AskContext; now?: boolean };

export interface SheetsApi {
  open(request: SheetRequest): void;
  close(): void;
}

export const SheetsContext = createContext<SheetsApi | null>(null);

export function useSheets(): SheetsApi {
  const s = useContext(SheetsContext);
  if (!s) throw new Error('useSheets outside <SheetHost>.');
  return s;
}
