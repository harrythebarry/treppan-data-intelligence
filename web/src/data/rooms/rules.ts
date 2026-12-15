/**
 * Datarooms: the rules the room page draws from (pure, tested in `rules.test.ts`). The repositories enforce the same
 * rules; these only decide what to offer, disable or explain.
 */
import { hasFigure } from '../../features/data/access';
import type { DataAttachment, Domain, EvidenceRef, Id, Kpi, Message, Room, RoomOutcome, RoomState, Tone, Unit, Widget } from '../../features/data/types';
import { fmt } from '../widgets/format';

const DAY = 86_400_000;
export const REOPEN_DAYS = 30;
/** A pre-read is cut this long before its meeting. */
export const PREREAD_HOURS = 2;

/** Where "Open a room" starts: a figure, a Data Lens signal, an Evidence case, or blank (with the figure it is about). */
export type OpenFrom = 'figure' | 'signal' | 'case' | 'blank';
export const OPEN_FROM: readonly OpenFrom[] = ['figure', 'signal', 'case', 'blank'];
export interface OpenRoomStart {
  from: OpenFrom;
  kpi?: string;
  slice?: string;
  signal?: string;
  /** An Evidence case id (`from: 'case'`). */
  case?: string;
}

/** The address parameters "Open a room" reads (and clears when it closes). */
export const OPEN_PARAMS = ['open', 'kpi', 'slice', 'signal', 'case'] as const;

/**
 * Reads "Open a room" from an address: `?open=figure&kpi=..&slice=..`, `?open=signal&signal=..`,
 * `?open=case&case=..`, `?open=blank`.
 */
export function openStartOf(params: URLSearchParams): OpenRoomStart | null {
  const from = params.get('open') as OpenFrom | null;
  if (!from || !OPEN_FROM.includes(from)) return null;
  const kpi = params.get('kpi') ?? undefined;
  const slice = params.get('slice') ?? undefined;
  const signal = params.get('signal') ?? undefined;
  const kase = params.get('case') ?? undefined;
  return { from, ...(kpi ? { kpi } : {}), ...(slice ? { slice } : {}), ...(signal ? { signal } : {}), ...(kase ? { case: kase } : {}) };
}

export const FIGURE_IN_TITLE = 'A title names people and directions, never a figure.';

/** The room's progress: Opened → Discussing → Decision proposed → Closed. */
export const STEPS = ['Opened', 'Discussing', 'Decision proposed', 'Closed'] as const;

export function stepOf(state: RoomState): number {
  switch (state) {
    case 'opened':
      return 0;
    case 'discussing':
      return 1;
    case 'decision_proposed':
      return 2;
    default:
      return 3;
  }
}

export type StepStatus = 'done' | 'now' | 'skipped' | 'todo';

/**
 * Each step's status for a room. A closed (or archived) room shows "Decision proposed" as done only when a decision
 * was proposed; otherwise it was skipped.
 */
export function progressOf(r: Pick<Room, 'state' | 'decision' | 'recorded'>): StepStatus[] {
  const at = stepOf(r.state);
  const decided = !!r.decision || !!r.recorded?.length;
  return STEPS.map((_, i) => {
    if (i === at) return 'now';
    if (i > at) return 'todo';
    if (i === 2 && at === 3 && !decided) return 'skipped';
    return 'done';
  });
}

export const STATE_LABEL: Record<RoomState, string> = {
  opened: 'Opened',
  discussing: 'Discussing',
  decision_proposed: 'Decision proposed',
  closed: 'Closed',
  archived: 'Archived',
};

export const STATE_TONE: Record<RoomState, Tone> = {
  opened: 'blue',
  discussing: 'blue',
  decision_proposed: 'amber',
  closed: 'green',
  archived: 'gray',
};

export const OUTCOME_LABEL: Record<RoomOutcome, string> = {
  decision: 'Decision recorded',
  tasks: 'Tasks raised',
  none: 'No action',
};

export const isClosed = (r: Pick<Room, 'state'>): boolean => r.state === 'closed' || r.state === 'archived';
export const isMember = (r: Pick<Room, 'owner' | 'members'>, me: Id | undefined): boolean => !!me && (r.owner === me || r.members.some((m) => m.person === me));

/** Why only the owner may do this, or null for the owner. */
export function ownerOnly(r: Pick<Room, 'owner'>, me: Id | undefined, ownerName: string): string | null {
  return r.owner === me ? null : `Only the room’s owner, ${ownerName}, can do this`;
}

/**
 * Why the room cannot be deleted, or null when it can: the owner only, never a record (closed, archived or with a
 * recorded decision), and not while a decision is proposed.
 */
export function deleteBlock(r: Pick<Room, 'owner' | 'state' | 'decision' | 'recorded'>, me: Id | undefined, ownerName: string): string | null {
  if (r.owner !== me) return `Only the room’s owner, ${ownerName}, can delete it`;
  if (isClosed(r)) return 'Closed rooms are kept as the record';
  if (r.decision?.recordedAt || r.recorded?.length) return 'Its recorded decision is kept as the record';
  if (r.decision && !r.decision.withdrawnAt) return 'A decision is proposed: withdraw it first';
  return null;
}

/** The last moment the room can be reopened, or null when it is not closed. */
export function reopenUntil(r: Pick<Room, 'state' | 'closedAt'>): Date | null {
  if (r.state !== 'closed' || !r.closedAt) return null;
  return new Date(Date.parse(r.closedAt) + REOPEN_DAYS * DAY);
}

/** Why it cannot be reopened, or null when it can. */
export function reopenBlock(r: Pick<Room, 'state' | 'closedAt' | 'owner'>, me: Id | undefined, ownerName: string, now = Date.now()): string | null {
  if (r.state === 'archived') return 'Archived rooms are kept as the record';
  if (r.state !== 'closed') return 'The room is open';
  const by = ownerOnly(r, me, ownerName);
  if (by) return by;
  const until = reopenUntil(r);
  if (until && until.getTime() < now) return 'Closed more than 30 days ago: kept as the record';
  return null;
}

/** The outcomes a room can close with, and why one is not available. */
export function closeOptions(r: Pick<Room, 'decision' | 'tasks'>): { outcome: RoomOutcome; label: string; hint: string; disabled: boolean }[] {
  const decided = !!r.decision && !r.decision.withdrawnAt;
  const raises = r.decision?.tasks?.length ?? 0;
  return [
    { outcome: 'decision', label: 'Record the decision', hint: decided ? `${r.decision?.textHidden ? 'The proposed decision (it states figures outside your data access)' : `“${r.decision?.text ?? ''}”`}${raises ? `. Raises ${raises} ${raises === 1 ? 'task' : 'tasks'} in Brain` : ''}` : 'Propose a decision first', disabled: !decided },
    { outcome: 'tasks', label: 'Tasks raised', hint: r.tasks.length ? `${r.tasks.length} ${r.tasks.length === 1 ? 'task' : 'tasks'} raised from the room` : 'Raise a task from the room first', disabled: !r.tasks.length },
    { outcome: 'none', label: 'No action', hint: 'Nothing changes; the discussion is kept', disabled: false },
  ];
}

/** Members who have not answered the proposed decision (its proposer excepted). */
export function toAnswer(r: Pick<Room, 'members' | 'decision'>): Id[] {
  const d = r.decision;
  if (!d) return [];
  return r.members.map((m) => m.person).filter((p) => p !== d.by && !d.agreed.includes(p) && !d.disagreed.some((x) => x.who === p));
}

/**
 * Evidence a room offers to attach: its figure and its transactions (only to a reader who sees the room's figure), and
 * the answer cards and figures posted in it that the reader can open.
 */
export function evidenceChoices(r: Pick<Room, 'kpi'>, messages: Message[], kpiLabel: string, seesFigure: boolean): EvidenceRef[] {
  const out: EvidenceRef[] = seesFigure
    ? [
        { kind: 'figure', ref: r.kpi, label: 'The shared chart' },
        { kind: 'transactions', ref: r.kpi, label: `Transactions behind ${kpiLabel.toLowerCase()}` },
      ]
    : [];
  for (const m of messages) {
    if (m.deletedAt) continue;
    if (m.card) out.push({ kind: 'answer', ref: m.id, label: `Answer card: ${m.card.title}` });
    if (m.data?.values) out.push({ kind: 'figure', ref: m.id, label: `Figure posted: ${m.data.title}` });
  }
  return out;
}

export const evidenceKey = (e: EvidenceRef): string => `${e.kind}:${e.ref}:${e.label}`;

/** Whether a reply would be held: it states a figure and carries no evidence, no answer card and no data. */
export function wouldBeHeld(text: string, evidence: number, withData: boolean): boolean {
  return hasFigure(text) && evidence === 0 && !withData;
}

/**
 * Whether a title carries a figure. KPI names ("Payables due in 30 days") are names, not figures, so they are taken
 * out before looking for digits.
 */
export function titleHasFigure(title: string, kpiLabels: readonly string[]): boolean {
  let t = title.toLowerCase();
  for (const l of [...kpiLabels].sort((a, b) => b.length - a.length)) t = t.split(l.toLowerCase()).join(' ');
  return hasFigure(t);
}

/** The room's figure as people read it: "Collections vs plan, Tréppan Tower" ("Free cash" for the group). */
export const figureTitle = (label: string, slice: string): string => (slice === 'Group' ? label : `${label}, ${slice}`);

/** What a figure's change compares with, in the engine's words when it gives them, and its target. */
export function figureNote(f: { target?: number; compareLabel?: string | null }, unit: Unit, otherwise: string): string {
  const against = f.compareLabel ? `vs ${f.compareLabel}` : '';
  if (f.target === undefined) return against || otherwise;
  return [`target ${fmt(f.target, unit)}`, against].filter(Boolean).join(' · ');
}

/** The KPI tile that draws a KPI (the room's widget), if there is one. */
export function mainWidget(kpi: Id, widgets: readonly Widget[]): Widget | undefined {
  return widgets.find((w) => w.kpi === kpi && w.type === 'kpi') ?? widgets.find((w) => w.kpi === kpi);
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/** The month labels of a trend that ends on the load's month: ["Jun", ..., "Nov"]. */
export function monthLabels(loadAt: string, n: number): string[] {
  const d = new Date(loadAt);
  const out: string[] = [];
  for (let i = n - 1; i >= 0; i -= 1) {
    const m = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() - i, 1));
    out.push(MONTHS[m.getUTCMonth()]);
  }
  return out;
}

export const shortDate = (iso: string | Date): string => new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });
/** A task's due date as people read it: "5 Dec" stays, an ISO date ("2026-12-15") becomes "15 Dec". */
export const dueLabel = (due: string): string => (/^\d{4}-\d{2}-\d{2}/.test(due) && !Number.isNaN(Date.parse(due)) ? shortDate(due) : due);
export const dateTime = (iso: string): string => new Date(iso).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });

/** When a meeting's pre-read is cut. */
export const preReadAt = (meetsAt: string): Date => new Date(Date.parse(meetsAt) - PREREAD_HOURS * 3_600_000);
/** A moment as `<input type="datetime-local">` holds it, in the reader's own time. */
export function localInput(iso: string): string {
  const d = new Date(iso);
  const two = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}T${two(d.getHours())}:${two(d.getMinutes())}`;
}
export const repeatLabel = (days: number): string => (days === 1 ? 'every day' : days === 7 ? 'every week' : days % 7 === 0 ? `every ${days / 7} weeks` : `every ${days} days`);

/** The badge on a figure in a message: how it shows and until when. */
export function dataBadge(d: Pick<DataAttachment, 'status' | 'load' | 'until'>): string {
  if (d.status === 'snapshot') return `Snapshot · load of ${d.load.label}`;
  if (d.status === 'live') return `Live until ${shortDate(d.until ?? d.load.at)}`;
  return `Was live until ${shortDate(d.until ?? d.load.at)}`;
}

/** What the room was opened from, in words. */
export function subjectLabel(s: Room['subject']): string {
  switch (s.kind) {
    case 'figure':
      return 'From a figure';
    case 'signal':
      return 'From a Data Lens signal';
    case 'case':
      return 'From an Evidence case';
    case 'blank':
      return 'Opened blank';
  }
}

/** A data domain in words. */
export const DOMAIN_LABEL: Record<Domain, string> = {
  cash: 'Cash and treasury',
  receivables: 'Receivables',
  payables: 'Payables',
  vat: 'VAT and tax',
  close: 'Close and reconciliation',
  projects: 'Project finance',
  sales: 'Sales',
  profit: 'Profitability',
  work: 'Work figures',
};
/** A room's data scope in words: "Receivables, Tréppan Developments"; "Cash and treasury, the group". */
export const scopeLabel = (scope: Room['scope']): string => scope.map((s) => `${DOMAIN_LABEL[s.domain] ?? s.domain}, ${s.ref === 'Group' ? 'the group' : s.ref}`).join('; ');

export const filedLabel = (f: Room['filedUnder']): string | null => (f ? f.ref : null);
export const filedValue = (f: Room['filedUnder']): string => (f ? `${f.kind}|${f.ref}` : '');
export function parseFiled(v: string): Room['filedUnder'] {
  const [kind, ...rest] = v.split('|');
  const ref = rest.join('|');
  return (kind === 'department' || kind === 'project') && ref ? { kind, ref } : undefined;
}

/** The room's KPI, by id, from the catalogue. */
export const kpiOf = (kpis: readonly Kpi[] | undefined, id: Id): Kpi | undefined => kpis?.find((k) => k.id === id);

/** The address that opens "Open a room" (ids and slice names only, never a figure). */
export function openRoomPath(start: OpenRoomStart, base = '/data/rooms'): string {
  const q = new URLSearchParams({ open: start.from });
  if (start.kpi) q.set('kpi', start.kpi);
  if (start.slice) q.set('slice', start.slice);
  if (start.signal) q.set('signal', start.signal);
  if (start.case) q.set('case', start.case);
  return `${base}?${q.toString()}`;
}
