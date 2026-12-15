import type { Filters, Id } from '../../features/data/types';

/** The board's own panels, one at a time. */
export type BoardSheet =
  | { type: 'settings' }
  | { type: 'transfer' }
  | { type: 'share' }
  | { type: 'export'; pageId: Id; filters: Filters }
  | { type: 'subscribe' }
  | { type: 'history' }
  | { type: 'template' }
  | { type: 'page'; mode: 'add' }
  | { type: 'page'; mode: 'rename'; pageId: Id }
  | { type: 'widgets'; pageId: Id }
  | { type: 'drill'; widget: Id; row: string; filters: Filters }
  | { type: 'focus'; widget: Id; filters: Filters };
