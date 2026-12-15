/**
 * The signals list's rules: which filter shows what, how it sorts, the words and tones for a state and a severity,
 * and which actions a signal in a state offers (architecture 6, "Signal").
 */
import { HANDLED_SIGNAL_STATES, signalMoves } from '../../features/data/lens.repository';
import type { Id, MondayReview, Signal, SignalState, Tone, Unit } from '../../features/data/types';
import { fmt } from '../widgets/format';
import { OPEN_SIGNAL_STATES } from '../../features/data/types';

export const SIGNAL_FILTERS = ['open', 'mine', 'escalated', 'acknowledged', 'snoozed', 'dismissed', 'removed'] as const;
export type SignalFilterId = (typeof SIGNAL_FILTERS)[number];
export const FILTER_LABEL: Record<SignalFilterId, string> = {
  open: 'All open',
  mine: 'Assigned to me',
  escalated: 'Escalated',
  acknowledged: 'Acknowledged',
  snoozed: 'Snoozed',
  dismissed: 'Dismissed',
  removed: 'Lens removed',
};
export const isFilter = (v: string | null): v is SignalFilterId => !!v && (SIGNAL_FILTERS as readonly string[]).includes(v);

/**
 * Open, as the lifecycle (architecture 6) and Home's count have it: new, persisting or escalated. An acknowledged
 * signal has someone on it and has its own filter.
 */
export const isOpen = (s: Pick<Signal, 'state'>): boolean => OPEN_SIGNAL_STATES.includes(s.state);
/** Still in someone's hands: open, acknowledged or snoozed (Assigned to me; what deleting its lens closes). */
export const isInHand = (s: Pick<Signal, 'state'>): boolean => HANDLED_SIGNAL_STATES.includes(s.state);

export function matchesFilter(s: Signal, f: SignalFilterId, me: Id | undefined): boolean {
  switch (f) {
    case 'open':
      return isOpen(s);
    case 'mine':
      return !!me && s.owner === me && isInHand(s);
    case 'escalated':
      return s.state === 'escalated';
    case 'acknowledged':
      return s.state === 'acknowledged';
    case 'snoozed':
      return s.state === 'snoozed';
    case 'dismissed':
      return s.state === 'dismissed';
    case 'removed':
      return s.state === 'lens_removed';
  }
}

export interface SignalQuery {
  filter: SignalFilterId;
  severity?: Signal['severity'];
  lens?: Id;
  /** A company: signals on its projects (or on the company itself). */
  company?: string;
}

/** The signals a query shows. `companyOf` maps a slice (a project) to its company. */
export function querySignals(list: readonly Signal[], q: SignalQuery, me: Id | undefined, companyOf: (slice: string) => string | undefined): Signal[] {
  return list.filter(
    (s) =>
      matchesFilter(s, q.filter, me) &&
      (!q.severity || s.severity === q.severity) &&
      (!q.lens || s.lens === q.lens) &&
      (!q.company || s.slice === q.company || companyOf(s.slice) === q.company),
  );
}

export const SORTS = ['severity', 'severity_asc', 'newest', 'oldest', 'name'] as const;
export type SignalSort = (typeof SORTS)[number];
export const isSort = (v: string | null): v is SignalSort => !!v && (SORTS as readonly string[]).includes(v);

/** Sorts a copy: by severity (then longest running), by date, or by headline. */
export function sortSignals(list: readonly Signal[], by: SignalSort): Signal[] {
  const t = (s: Signal) => Date.parse(s.since) || 0;
  return [...list].sort((a, b) => {
    switch (by) {
      case 'severity':
        return b.severity - a.severity || t(a) - t(b);
      case 'severity_asc':
        return a.severity - b.severity || t(a) - t(b);
      case 'newest':
        return t(b) - t(a);
      case 'oldest':
        return t(a) - t(b);
      case 'name':
        return a.headline.localeCompare(b.headline);
    }
  });
}

export const STATE: Record<SignalState, { label: string; tone: Tone }> = {
  new: { label: 'New', tone: 'blue' },
  persisting: { label: 'Persisting', tone: 'amber' },
  escalated: { label: 'Escalated', tone: 'red' },
  acknowledged: { label: 'Acknowledged', tone: 'gray' },
  snoozed: { label: 'Snoozed', tone: 'purple' },
  dismissed: { label: 'Dismissed', tone: 'gray' },
  resolved: { label: 'Resolved', tone: 'green' },
  lens_removed: { label: 'Lens removed', tone: 'gray' },
};

export const SEVERITY: Record<Signal['severity'], { label: string; tone: Tone }> = {
  3: { label: 'High', tone: 'red' },
  2: { label: 'Medium', tone: 'amber' },
  1: { label: 'Low', tone: 'gray' },
};

/**
 * What a person can do to a signal in its state: the repository's lifecycle rule, so the buttons and the checks agree.
 * Raise task, Open a Dataroom and Evidence stay open throughout.
 */
export const signalActions = (state: SignalState): ReturnType<typeof signalMoves> => signalMoves(state);

/** A date as people read it ("14 Nov"). */
export const day = (iso: string): string => {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });
};

/** The earliest day a signal can be snoozed to (tomorrow), as an `<input type="date">` value. */
export function tomorrowInput(now = Date.now()): string {
  const d = new Date(now + 86_400_000);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

/** A date input's value as the moment the signal comes back: that day's first load (06:00, local time). */
export function snoozeUntil(value: string): string | null {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return null;
  const d = new Date(`${value}T06:00:00`);
  return Number.isNaN(d.getTime()) ? null : d.toISOString();
}

/**
 * A number on a slice's trend: in the KPI's unit, or in the signal's own measure when it has one
 * ("11 weeks covered", "2.6 AED M"), since a slice's series need not be in the KPI's unit.
 */
export function signalNumber(v: number, unit: Unit | undefined, measure: string | undefined): string {
  if (unit && !measure) return fmt(v, unit);
  const n = v.toLocaleString('en-GB', { maximumFractionDigits: Math.abs(v) < 10 ? 2 : 1 });
  if (measure === 'AED M') return `AED ${n}M`;
  if (measure?.startsWith('AED ')) return `${fmt(v, 'aed')}${measure.slice(3)}`;
  return measure ? `${n} ${measure}` : n;
}

type Move = MondayReview['moved'][number];

/** What a week did to a signal, in the order a Monday meeting takes them: worse, new, better, handled. */
const WEEK: { title: string; changes: Move['change'][] }[] = [
  { title: 'Got worse', changes: ['escalated'] },
  { title: 'New', changes: ['opened', 'reopened', 'lens_restored'] },
  { title: 'Recovered', changes: ['resolved'] },
  { title: 'Being handled', changes: ['acknowledged', 'snoozed', 'dismissed', 'lens_removed'] },
];

export const movedGroups = (moved: readonly Move[]): { title: string; rows: Move[] }[] =>
  WEEK.map((g) => ({ title: g.title, rows: moved.filter((m) => g.changes.includes(m.change)) })).filter((g) => g.rows.length);
