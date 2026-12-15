/**
 * The lens sheet's form: its draft, the checks a person sees before saving (the server checks again), and the
 * create or patch it sends.
 */
import { hasFigure, withoutFigures } from '../../features/data/access';
import type { Kpi, Lens, LensCreate, LensGoal, LensGoalOp, LensKind, Slice } from '../../features/data/types';
import { fromInput, toInput } from './goal';

export interface LensDraft {
  name: string;
  objective: string;
  kpi: string;
  kind: LensKind;
  op: LensGoalOp;
  /** As typed (AED in millions). */
  value: string;
  slice: Slice;
  groups: string[];
  days: string;
  owner: string;
  rule: string;
  /** Raw tables it also watches, comma separated. */
  tables: string;
}

export type LensErrors = Partial<Record<'name' | 'objective' | 'kpi' | 'value' | 'audience', string>>;

export function draftOf(lens: Lens | undefined, kpis: readonly Kpi[], fallbackOwner: string): LensDraft {
  if (!lens) {
    return { name: '', objective: '', kpi: '', kind: 'threshold', op: 'min', value: '', slice: 'project', groups: ['The KPI’s owner', 'Project leads'], days: '7', owner: fallbackOwner, rule: '', tables: '' };
  }
  const unit = kpis.find((k) => k.id === lens.kpi)?.unit ?? 'count';
  return {
    name: lens.name,
    objective: lens.objective,
    kpi: lens.kpi,
    kind: lens.kind,
    op: lens.goal.op,
    value: toInput(lens.goal.value, unit),
    slice: lens.slice,
    groups: [...lens.audience.groups],
    days: String(lens.escalateAfterDays),
    owner: lens.owner,
    rule: lens.rule.text,
    tables: lens.watches.tables.join(', '),
  };
}

/** The draft's goal in the KPI's unit (undefined value when none was typed). */
export function goalOf(d: Pick<LensDraft, 'op' | 'value'>, kpi: Pick<Kpi, 'unit'> | undefined): LensGoal {
  if (d.op === 'min' || d.op === 'max') return { op: d.op, value: kpi ? fromInput(d.value, kpi.unit) : undefined };
  return { op: d.op };
}

/**
 * What choosing a KPI does to the goal: a line on the KPI's good side, at its target when it has one; without a
 * target the value is left for the person to type (never a silent switch to "no line" or "not rising").
 */
export function goalForKpi(kpi: Pick<Kpi, 'target' | 'up' | 'unit'>): Pick<LensDraft, 'op' | 'value'> {
  return { op: kpi.up ? 'min' : 'max', value: kpi.target !== undefined ? toInput(kpi.target, kpi.unit) : '' };
}

/**
 * Whether choosing `next` should reset the goal: always when editing a lens (its number was for another KPI) or when
 * the unit changes; on a new lens, only while the person has not set the goal themselves.
 */
export const resetsGoal = (prev: Pick<Kpi, 'id' | 'unit'> | undefined, next: Pick<Kpi, 'id' | 'unit'>, editing: boolean, touched: boolean): boolean =>
  prev?.id !== next.id && (editing || !touched || prev?.unit !== next.unit);

const ONES = ['zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', 'eleven', 'twelve', 'thirteen', 'fourteen', 'fifteen', 'sixteen', 'seventeen', 'eighteen', 'nineteen'];
const TENS = ['', '', 'twenty', 'thirty', 'forty', 'fifty', 'sixty', 'seventy', 'eighty', 'ninety'];
const inWords = (n: number): string => (n < 20 ? ONES[n] : `${TENS[Math.floor(n / 10)]}${n % 10 ? `-${ONES[n % 10]}` : ''}`);

/**
 * The name a lens proposed from a widget starts with: the widget's title and the kind, with no figure. A period in
 * the title ("Over 90 days", "due in 30 days") is written in words; any other figure is taken out.
 */
export function proposalName(title: string, kind: string): string {
  const worded = title.replace(/\b(\d{1,2})(?=\s+(day|days|week|weeks|month|months|year|years)\b)/gi, (m) => inWords(Number(m)));
  const name = `${withoutFigures(worded) || 'Figure'}: ${kind}`;
  return hasFigure(name) ? withoutFigures(name) : name;
}

export function validateLens(d: LensDraft, kpi: Kpi | undefined): LensErrors {
  const e: LensErrors = {};
  if (!d.name.trim()) e.name = 'Give the lens a name.';
  else if (hasFigure(d.name)) e.name = 'A name carries names and directions, never a figure.';
  if (!d.objective.trim()) e.objective = 'Write the objective as a sentence that should hold.';
  if (!d.kpi || !kpi) e.kpi = 'A lens is always tied to a KPI: choose one.';
  if ((d.op === 'min' || d.op === 'max') && goalOf(d, kpi).value === undefined) e.value = 'Give the objective a number, or choose a lens with no line.';
  if (!d.groups.length) e.audience = 'Choose who the lens tells.';
  return e;
}

/** The create (or, for an edit, the full patch) the draft sends. */
export function inputOf(d: LensDraft, kpi: Kpi, existing?: Lens): LensCreate {
  const goal = goalOf(d, kpi);
  const tables = d.tables
    .split(',')
    .map((t) => t.trim())
    .filter(Boolean);
  return {
    name: d.name.trim(),
    objective: d.objective.trim(),
    kind: d.kind,
    kpi: kpi.id,
    goal,
    watches: { boards: existing?.watches.boards ?? [], kpis: [kpi.id, ...(existing?.watches.kpis.filter((k) => k !== kpi.id && k !== existing.kpi) ?? [])], tables },
    rule: { kind: d.kind, text: d.rule.trim() || d.objective.trim(), ...(goal.value !== undefined ? { threshold: goal.value } : {}) },
    slice: d.slice,
    audience: { groups: d.groups, people: existing?.audience.people ?? [] },
    escalateAfterDays: Number(d.days),
    owner: d.owner,
  };
}

/** The line a lens started from a figure holds it to: its target on its good side, else not rising for a figure that should stay low. */
export function startGoal(kpi: Pick<Kpi, 'target' | 'up' | 'unit'>): Pick<LensDraft, 'op' | 'value'> {
  return !kpi.up && kpi.target === undefined ? { op: 'norise', value: '' } : goalForKpi(kpi);
}

/** The objective in words, saying exactly what the goal checks (the number itself stays in the goal). */
export function objectiveFor(label: string, op: LensGoalOp, slice: Slice): string {
  const of = `Every ${slice === 'company' ? 'company' : 'project'}’s ${label.toLowerCase()}`;
  if (op === 'min') return `${of} stays at or above its line`;
  if (op === 'max') return `${of} stays at or below its line`;
  return op === 'norise' ? `${of} does not rise three months running` : `The records behind ${label.toLowerCase()} pass their checks`;
}
