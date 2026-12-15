/**
 * How a lens's goal reads and draws: the words for it, the value as a person types it (AED in millions), the month
 * labels under a trend, and whether a lens holds. The rules themselves (`breachAt`, `goalHolds`, ...) are the
 * repository's, so the mocks and the screens agree.
 */
import { breaches, goalHasLine, goalHolds } from '../../features/data/lens.repository';
import type { AudienceRule, Figure, Kpi, Lens, LensGoal, LensGoalOp, LensKind, Slice, Tone, Unit } from '../../features/data/types';
import { fmt } from '../widgets/format';

export { breaches, goalHasLine, goalHolds };

export const GOAL_OPS: { value: LensGoalOp; label: string }[] = [
  { value: 'min', label: 'At least' },
  { value: 'max', label: 'At most' },
  { value: 'norise', label: 'Not rising three months running' },
  { value: 'none', label: 'No line (a data-quality lens)' },
];

export const LENS_KINDS: { value: LensKind; label: string }[] = [
  { value: 'plan', label: 'Plan against actual' },
  { value: 'threshold', label: 'Threshold' },
  { value: 'trend', label: 'Trend' },
  { value: 'reconciliation', label: 'Reconciliation' },
  { value: 'restatement', label: 'Restatement' },
  { value: 'quality', label: 'Data quality' },
  { value: 'opportunity', label: 'Opportunity' },
];
export const kindLabel = (k: LensKind): string => LENS_KINDS.find((x) => x.value === k)?.label ?? k;

export const SLICES: { value: Slice; label: string }[] = [
  { value: 'project', label: 'By project' },
  { value: 'company', label: 'By company' },
  { value: 'counterparty', label: 'By counterparty' },
  { value: 'account', label: 'By bank account' },
];
export const sliceLabel = (s: Slice): string => SLICES.find((x) => x.value === s)?.label ?? s;

/** The named groups a lens can tell (design 8.2, "Audience"). */
export const AUDIENCE_GROUPS = ['The KPI’s owner', 'Project leads', 'Board followers', 'CFO as fallback'] as const;
export const audienceText = (a: AudienceRule): string => a.groups.join(' · ') || 'Nobody yet';

export const ESCALATE_DAYS = [0, 3, 5, 7, 14] as const;
export const escalateText = (days: number): string => (days === 0 ? 'Immediately' : `After ${days} days, to the owner’s head, then the CFO`);

/** The unit a person types a goal in. */
export const unitWord = (u: Unit): string => ({ pct: '%', aed: 'AED M', days: 'days', count: 'count' })[u];
/** A goal value as the input shows it (AED in millions). */
export const toInput = (v: number | undefined, u: Unit): string => (v === undefined || !Number.isFinite(v) ? '' : String(u === 'aed' ? Number((v / 1e6).toFixed(1)) : v));
/** What a person typed, as a goal value in the KPI's unit; undefined when it is not a number. */
export function fromInput(s: string, u: Unit): number | undefined {
  const t = s.replace(/[\s,%]/g, '').replace(/^AED/i, '').replace(/M$/i, '');
  if (!t || !/^-?\d*\.?\d+$/.test(t)) return undefined;
  const n = Number(t);
  return Number.isFinite(n) ? (u === 'aed' ? n * 1e6 : n) : undefined;
}

/** The goal in words, with its number (only ever shown to someone who sees the KPI). */
export function goalText(g: LensGoal | undefined, unit: Unit): string {
  if (!g || g.op === 'none') return 'No line on this KPI: the lens has its own check';
  if (g.op === 'norise') return 'Objective: no rise three months running';
  const v = goalHasLine(g) ? fmt(g.value, unit) : '…';
  return `Objective: ${g.op === 'min' ? 'at least' : 'at most'} ${v}`;
}
/** The short label on the dashed line. */
export const goalMark = (g: LensGoal & { value: number }, unit: Unit): string => `${g.op === 'min' ? '≥' : '≤'} ${fmt(g.value, unit)}`;

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/** Month labels for a trend of `n` month ends ending in the load's month, oldest first ("Jun" … "Nov"). */
export function monthLabels(n: number, loadAt: string): string[] {
  const end = new Date(loadAt);
  const base = Number.isNaN(end.getTime()) ? new Date() : end;
  return Array.from({ length: n }, (_, i) => {
    const m = (((base.getUTCMonth() - (n - 1 - i)) % 12) + 12) % 12;
    return MONTHS[m];
  });
}

export type Verdict = 'holds' | 'breached' | 'found' | 'not_running';
export const VERDICT: Record<Verdict, { label: string; tone: Tone }> = {
  holds: { label: 'Holds', tone: 'green' },
  breached: { label: 'Breached', tone: 'red' },
  /** A lens that looks for something, not against a line, and found it: a place to act, or a change in a source. */
  found: { label: 'Found something', tone: 'blue' },
  not_running: { label: 'Not running', tone: 'gray' },
};

/** Whether what a lens finds is something to look at, not a breached line: a place to act, or a change in a source. */
const looksFor = (kind: LensKind | undefined, goal: LensGoal): boolean => kind === 'opportunity' || (kind === 'quality' && goal.op === 'none');

/**
 * Whether a lens holds on the active load: not running unless active; the engine's verdict once it has checked the lens
 * (it looks at every slice, and at the last whole month); before that its goal against the KPI's trend, when the person
 * sees the figure.
 */
export function lensVerdict(lens: Pick<Lens, 'status' | 'holds' | 'goal' | 'deletedAt' | 'checked'> & { kind?: LensKind }, figure?: Pick<Figure, 'trend'>): Verdict {
  if (lens.deletedAt || lens.status !== 'active') return 'not_running';
  if (lens.checked) return lens.holds ? 'holds' : looksFor(lens.kind, lens.goal) ? 'found' : 'breached';
  const holds = figure && lens.goal.op !== 'none' && figure.trend.length ? goalHolds(lens.goal, figure.trend) : lens.holds;
  return holds ? 'holds' : 'breached';
}

/** The verdict a draft goal gets in the lens sheet's preview: none until a line has its number. */
export function draftVerdict(goal: LensGoal, figure?: Pick<Figure, 'trend'>): Verdict | null {
  if ((goal.op === 'min' || goal.op === 'max') && !goalHasLine(goal)) return null;
  return lensVerdict({ status: 'active', holds: true, goal }, figure);
}

/** The label of a lens's status. */
export const STATUS: Record<Lens['status'], { label: string; tone: Tone }> = {
  proposed: { label: 'Proposed', tone: 'amber' },
  active: { label: 'Active', tone: 'blue' },
  paused: { label: 'Paused', tone: 'gray' },
  rejected: { label: 'Rejected', tone: 'gray' },
};

/** How many points of a trend breach a goal. */
export const breachCount = (g: LensGoal | undefined, values: readonly number[]): number => breaches(g, values).filter(Boolean).length;

/** The sentence a screen reader hears for a lens drawn on a KPI. */
export function lensSummary(kpi: Pick<Kpi, 'label' | 'unit'>, values: readonly number[], months: readonly string[], g: LensGoal | undefined, verdict?: Verdict | null): string {
  const n = breachCount(g, values);
  const now = values.length ? fmt(values[values.length - 1], kpi.unit) : '–';
  return `${kpi.label}, ${months[0] ?? ''} to ${months[months.length - 1] ?? ''}, now ${now}. ${goalText(g, kpi.unit)}.${n ? ` ${n} ${n === 1 ? 'month breaches' : 'months breach'} it.` : ''}${verdict ? ` ${VERDICT[verdict].label}.` : ''}`;
}
