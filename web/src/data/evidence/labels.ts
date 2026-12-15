/**
 * How Evidence writes its states, in words and in a tone (status is always in words as well as colour), and the
 * small pure rules the pages share: which decision leads for a verdict, which cases a filter keeps, the queue's counts.
 */
import type { CaseDecision, CaseKind, Case, SourceKind, TaskState, Tone, Verdict } from '../../features/data/types';
import type { GatePartState, Priority } from '../../features/data/evidence.repository';

export const VERDICT: Record<Verdict, { label: string; tone: Tone }> = {
  supported: { label: 'Supported', tone: 'green' },
  not_yet: { label: 'Not yet supported', tone: 'amber' },
  contradicted: { label: 'Contradicted', tone: 'red' },
  cannot_check: { label: 'Cannot be checked', tone: 'gray' },
};

export const CASE_KIND: Record<CaseKind, string> = { task_done: 'Task marked done', claim: 'Claim', ai_work: 'AI employee' };

/**
 * Each decision: its button, the toast the decider sees (`done`, which may say "your"), and the neutral status
 * everyone else reads on the case (`status`). The toasts say only what happens: the decision and its trace on the task.
 */
export const DECISION: Record<CaseDecision, { label: string; done: string; status: string }> = {
  accept: { label: 'Accept', done: 'Accepted: done, on the evidence', status: 'Accepted on the evidence' },
  wait: { label: 'Wait for the figure', done: 'Waiting for the figure: the task stays open until it reaches its target', status: 'Waiting for the figure' },
  more: { label: 'Ask for more evidence', done: 'More evidence asked: what was not found and where it was looked for are on the task’s activity', status: 'More evidence asked' },
  correct: { label: 'Ask for a correction', done: 'Correction asked: recorded on the case', status: 'Correction asked' },
  confirm: { label: 'Ask who can confirm', done: 'Confirmation asked: recorded on the case and the task’s activity', status: 'Confirmation asked' },
  reopen: { label: 'Reopen the task', done: 'Reopened: the task goes back to its owner with your reason', status: 'Reopened, with a reason' },
  override: { label: 'Accept anyway, with a reason', done: 'Accepted with your reason, recorded on the case', status: 'Accepted anyway, with a reason' },
};

/**
 * A case from the data engine is about a task that Brain holds: deciding it records the decision and tells the task's
 * owner, and the task's own status is changed in Brain. Its words say that, and no more.
 */
const ASKED = { label: 'Ask to reopen the task', status: 'Asked to reopen it, with a reason' };
const isLive = (c: Pick<Case, 'state'>): boolean => c.state !== undefined;

/** A decision's button on this case. */
export function decisionLabel(what: CaseDecision, c: Pick<Case, 'state'>): string {
  return what === 'reopen' && isLive(c) ? ASKED.label : DECISION[what].label;
}

/** A decision as everyone reads it on this case. */
export function decisionStatus(what: CaseDecision, c: Pick<Case, 'state'>): string {
  return what === 'reopen' && isLive(c) ? ASKED.status : DECISION[what].status;
}

/** What the decider is told once it is recorded. `tells`: somebody else owns the task, and hears of it. */
export function decisionDone(what: CaseDecision, c: Pick<Case, 'state'>, tells: boolean): string {
  if (!isLive(c)) return DECISION[what].done;
  return `${decisionStatus(what, c)}: recorded on the case${tells ? ', and the task’s owner is told' : ''}`;
}

/** A case's verdict as a tag: while it is being checked, or when the check did not finish, it has none. */
export function verdictTag(c: Pick<Case, 'state' | 'verdict'>): { label: string; tone: Tone } {
  if (c.state === 'checking') return { label: 'Checking', tone: 'gray' };
  if (c.state === 'failed') return { label: 'Not checked', tone: 'gray' };
  return VERDICT[c.verdict];
}

/** The decision a verdict leads with (the case page's primary button). */
export function primaryDecision(verdict: Verdict): CaseDecision {
  if (verdict === 'supported') return 'accept';
  if (verdict === 'not_yet') return 'wait';
  if (verdict === 'contradicted') return 'correct';
  return 'confirm';
}

export type CaseFilter = 'all' | 'tasks' | 'claims' | 'ai';
export const CASE_FILTERS: { id: CaseFilter; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'tasks', label: 'Tasks done' },
  { id: 'claims', label: 'Claims' },
  { id: 'ai', label: 'AI work' },
];
const KIND_OF: Record<Exclude<CaseFilter, 'all'>, CaseKind> = { tasks: 'task_done', claims: 'claim', ai: 'ai_work' };

export const isCaseFilter = (v: string | null): v is CaseFilter => v === 'all' || v === 'tasks' || v === 'claims' || v === 'ai';

/** The cases a filter keeps. */
export function filterCases(cases: readonly Case[], filter: CaseFilter): Case[] {
  return filter === 'all' ? [...cases] : cases.filter((c) => c.kind === KIND_OF[filter]);
}

/** Counts per filter, for the chips. */
export function caseCounts(cases: readonly Case[]): Record<CaseFilter, number> {
  return { all: cases.length, tasks: filterCases(cases, 'tasks').length, claims: filterCases(cases, 'claims').length, ai: filterCases(cases, 'ai').length };
}

/** How a case reads in its status line, the same for every reader whoever decided it. */
export function caseStatus(c: Pick<Case, 'decision' | 'overrideRequest' | 'state'>): string {
  if (c.decision) return decisionStatus(c.decision.what, c);
  return c.overrideRequest ? 'Open · asked to close it anyway' : 'Open';
}

export const TASK_STATE: Record<TaskState, { label: string; tone: Tone }> = {
  open: { label: 'To do', tone: 'gray' },
  in_progress: { label: 'In progress', tone: 'blue' },
  awaiting_evidence: { label: 'Awaiting evidence', tone: 'amber' },
  done: { label: 'Done', tone: 'green' },
  done_override: { label: 'Closed with a reason', tone: 'amber' },
  verified: { label: 'Verified', tone: 'green' },
  not_verified: { label: 'Closed, not verified', tone: 'gray' },
};

export const GATE_PART: Record<GatePartState, { label: string; tone: Tone }> = {
  met: { label: 'Met', tone: 'green' },
  not_met: { label: 'Not met', tone: 'red' },
  waiting: { label: 'Waiting', tone: 'amber' },
};

export const PRIORITY: Record<Priority, string> = { urgent: 'Urgent', high: 'High', medium: 'Medium', low: 'Low', none: 'None' };

/** Where Evidence can look, with the label a source gets by default. */
export const SOURCE_KINDS: { kind: SourceKind; label: string }[] = [
  { kind: 'figure', label: 'The figure' },
  { kind: 'bank', label: 'Bank lines' },
  { kind: 'ledger', label: 'The ledger' },
  { kind: 'mail', label: 'Mail' },
  { kind: 'whatsapp', label: 'WhatsApp' },
  { kind: 'documents', label: 'The project’s documents' },
  { kind: 'meeting', label: 'Meeting minutes' },
  { kind: 'portal', label: 'A portal’s confirmation' },
  { kind: 'approvals', label: 'The approval record' },
  { kind: 'other', label: 'Not searchable: who can confirm' },
];

export const DRAFTED_FROM: Record<string, string> = { meeting: 'a meeting', figure: 'a figure', room: 'a Dataroom', checklist: 'the close checklist', playbook: 'a playbook', manual: 'written by hand' };

/** "2026-12-05" → "5 Dec 2026". A day stays that day everywhere; a moment is shown in the reader's own time. */
export function dayLabel(iso: string | undefined): string {
  if (!iso) return '–';
  const d = new Date(iso.length === 10 ? `${iso}T00:00:00Z` : iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', ...(iso.length === 10 ? { timeZone: 'UTC' } : {}) });
}

/** "21 Nov, 09:40" for an activity time, in the reader's own time. */
export function whenLabel(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
}

/** Whole days a due date is past `now` (0 when not late). */
export function daysLate(dueIso: string, now: number, closed: boolean): number {
  if (closed) return 0;
  const due = Date.parse(dueIso.length === 10 ? `${dueIso}T23:59:59Z` : dueIso);
  if (Number.isNaN(due) || due >= now) return 0;
  return Math.ceil((now - due) / 86_400_000);
}
