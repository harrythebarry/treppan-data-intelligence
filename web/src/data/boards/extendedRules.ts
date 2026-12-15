/** Words and rules of publishing, sending and history. Pure; no figure is written anywhere here. */
import type { BoardAudience, BoardPlace, BoardSubscription, BoardVersion, Cadence } from '../../features/data/types';
import { plural } from './boardRules';

/** A tile of Brain's work figures, not of the widget library. */
export const isWorkTile = (widget: string): boolean => widget.startsWith('wk-');

export const placeKey = (p: Pick<BoardPlace, 'scope' | 'ref'>): string => `${p.scope}:${p.ref ?? ''}`;

const LEVEL: Record<BoardPlace['scope'], string> = { department: 'Department', company: 'Company', group: 'Everyone' };
export const placeLabel = (p: BoardPlace): string => (p.scope === 'group' ? 'The group (everyone with Databoards)' : `${LEVEL[p.scope]}: ${p.name}`);

/** Before publishing: how many would see it, and how many of them would see none of its figures. */
export function audienceWords(a: BoardAudience): string {
  if (!a.members) return 'Nobody there has opened the app yet. They will see it when they do.';
  const who = `${plural(a.members, 'person', 'people')} there ${a.members === 1 ? 'has' : 'have'} Databoards.`;
  if (!a.noFinance) return `${who} Each of them sees at least one of its figures.`;
  const locked = 'no finance figures on it: every tile is locked for them.';
  if (a.noFinance < a.members) return `${who} ${a.noFinance} of them ${a.noFinance === 1 ? 'sees' : 'see'} ${locked}`;
  return a.members === 1 ? `${who} They see ${locked}` : `${who} All of them see ${locked}`;
}

export const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
export const CADENCE: Record<Cadence, string> = { daily: 'Every day', weekly: 'Every week', monthly: 'The first of every month' };

export function sendingWords(s: Pick<BoardSubscription, 'cadence' | 'weekday' | 'hour' | 'channels'>): string {
  const when = s.cadence === 'weekly' ? `Every ${WEEKDAYS[s.weekday ?? 0]}` : CADENCE[s.cadence];
  const by = s.channels.map((c) => ({ app: 'in the app', email: 'by email', whatsapp: 'by WhatsApp' })[c]).join(' and ');
  return `${when} at ${String(s.hour).padStart(2, '0')}:00, Dubai time, ${by}`;
}

const ACTIONS: Record<string, string> = {
  'board.created': 'Created',
  'board.updated': 'Settings changed',
  'board.restored': 'Restored',
  'board.transferred': 'Ownership transferred',
  'board.shaped': 'Shaped with a sentence',
  'board.certified': 'Certified',
  'board.uncertified': 'Certification ended',
  'board.layout_restored': 'An earlier layout put back',
  'page.created': 'Page added',
  'page.updated': 'Page changed',
  'page.moved': 'Page moved',
  'page.deleted': 'Page deleted',
  'page.restored': 'Page restored',
  'widget.added': 'Tile added',
  'widget.moved': 'Tile moved',
  'widget.resized': 'Tile resized',
  'widget_ref.deleted': 'Tile removed',
  'widget_ref.restored': 'Tile restored',
};
export const actionWords = (v: Pick<BoardVersion, 'action'>): string => ACTIONS[v.action] ?? 'Changed';

export const layoutWords = (v: Pick<BoardVersion, 'pages'>): string => {
  const tiles = v.pages.reduce((n, p) => n + p.tiles.length, 0);
  return `${plural(v.pages.length, 'page')}, ${plural(tiles, 'tile')}`;
};
