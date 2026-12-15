import type { Filters, Id } from '../../features/data/types';

/** The board's own panels, one at a time. */
export type BoardSheet =
  | { type: 'settings' }
  | { type: 'transfer' }
  | { type: 'share' }
  | { type: 'page'; mode: 'add' }
  | { type: 'page'; mode: 'rename'; pageId: Id }
  | { type: 'widgets'; pageId: Id }
  | { type: 'drill'; widget: Id; row: string; filters: Filters }
  | { type: 'focus'; widget: Id; filters: Filters };
