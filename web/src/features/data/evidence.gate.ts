/**
 * The evidence gate's rules, as pure functions: whether the tagged figure reaches its target, the state of each part
 * the gate asks for, and what "Mark done" does with them. The mocks use these to answer as the server would; on a
 * backend the server computes the same and the page only draws it.
 *
 * Rules (design 10.3, the prototype's gate):
 * - Figure: met only when the latest two loads both reach the target ("two loads agree"); one load is "waiting".
 * - Evidence found: needs a description of what to look for; met when it is found where it says to look.
 * - Reviewer accepts: waiting until the named person accepts.
 * - The gate is met when every part chosen is met. Marking done with no gate closes the task unchecked; with no
 *   description (and no gate, or a gate that asks for evidence) it closes as "not verified".
 */
import type { EvidenceGate, GatePart, GateStatus, KpiDirection, MarkDoneResult, TaskKpi } from './evidence.repository';
import type { Assertion, Id, TaskState, Unit, Verdict } from './types';

/** The figure, written as the Data app writes it (`src/data/widgets/format.ts`). */
export function figureText(v: number, unit: Unit): string {
  if (!Number.isFinite(v)) return '–';
  if (unit === 'aed') {
    const a = Math.abs(v);
    const s = v < 0 ? '−' : '';
    if (a >= 1e6) return `${s}AED ${(a / 1e6).toFixed(1)}M`;
    if (a >= 1e3) return `${s}AED ${Math.round(a / 1e3)}K`;
    return `${s}AED ${Math.round(a)}`;
  }
  if (unit === 'pct') return `${v.toFixed(1)}%`;
  if (unit === 'days') return `${Math.round(v)} days`;
  return String(Math.round(v));
}

/** Whether a value reaches the target in the tag's direction. */
export function reaches(value: number, target: number, direction: KpiDirection): boolean {
  return direction === 'down' ? value <= target : value >= target;
}

/** "≥" or "≤", the way the target reads on the chip. */
export const relation = (direction: KpiDirection): string => (direction === 'down' ? '≤' : '≥');

/** The task states that are closed. */
export const CLOSED_STATES: readonly TaskState[] = ['done', 'done_override', 'verified', 'not_verified'];
export const isClosed = (s: TaskState): boolean => CLOSED_STATES.includes(s);

export interface GateFacts {
  gate: EvidenceGate;
  /** The tagged KPI as the reader sees it, if any. */
  kpi?: TaskKpi;
  /** The server's facts on the figure: the latest and previous load's value and the target (never sent to a reader outside access). */
  facts?: { latest?: number; previous?: number; target: number };
  /** Whether the task has a description of what to look for, and where (its sources, in words). */
  description?: { where: string };
  evidenceFound: boolean;
  accepted?: { by: Id };
  /** The reviewer's name, and whether the reader is the reviewer ("Waiting for you"). */
  reviewerName?: string;
  readerIsReviewer?: boolean;
  acceptedWhen?: string;
}

/** Each part the gate asks for, with its live state and why. */
export function gateStatus(f: GateFacts): GateStatus {
  const parts: GatePart[] = [];
  const k = f.kpi;
  if (f.gate.figure) {
    const facts = f.facts;
    if (!k || !facts) {
      parts.push({ key: 'figure', label: 'The figure reaches its target', state: 'not_met', why: 'No KPI is tagged: tag one, or take this part out of the gate' });
    } else {
      const nowOk = facts.latest !== undefined && reaches(facts.latest, facts.target, k.direction);
      const prevOk = facts.previous !== undefined && reaches(facts.previous, facts.target, k.direction);
      const state = nowOk && prevOk ? 'met' : nowOk ? 'waiting' : 'not_met';
      if (!k.visible) {
        parts.push({ key: 'figure', label: 'The tagged KPI reaches its target', state, why: 'Outside your data access' });
      } else {
        const unit = k.unit ?? 'count';
        const rel = `target ${relation(k.direction)} ${figureText(facts.target, unit)}`;
        const now = facts.latest !== undefined ? figureText(facts.latest, unit) : '–';
        const label = `${k.label ?? 'The tagged KPI'} reaches its target`;
        const why = state === 'met' ? `${now} on two loads that agree · ${rel}` : state === 'waiting' ? `${now} on the latest load · waiting for a second load to agree · ${rel}` : `${now} now · ${rel}`;
        parts.push({ key: 'figure', label, state, why });
      }
    }
  }
  if (f.gate.evidence) {
    if (!f.description) parts.push({ key: 'evidence', label: 'Evidence found', state: 'not_met', why: 'No description of what to look for' });
    else parts.push({ key: 'evidence', label: 'Evidence found', state: f.evidenceFound ? 'met' : 'not_met', why: f.evidenceFound ? `Found in: ${f.description.where}` : `Not found yet in: ${f.description.where}` });
  }
  if (f.gate.reviewer) {
    const name = f.reviewerName ?? 'The reviewer';
    parts.push(
      f.accepted
        ? { key: 'reviewer', label: `${name} accepts`, state: 'met', why: `Accepted by ${name}${f.acceptedWhen ? `, ${f.acceptedWhen}` : ''}` }
        : { key: 'reviewer', label: `${name} accepts`, state: 'waiting', why: `Waiting for ${f.readerIsReviewer ? 'you' : name}` },
    );
  }
  const missing = parts.filter((p) => p.state !== 'met');
  return { parts, met: parts.length > 0 && missing.length === 0, missing };
}

/** The figure part as the server judges it: from the facts, whatever the reader may see (used for the verdict). */
export function figureMet(latest: number | undefined, previous: number | undefined, target: number | undefined, direction: KpiDirection): boolean {
  return latest !== undefined && previous !== undefined && target !== undefined && reaches(latest, target, direction) && reaches(previous, target, direction);
}

/** The verdict of a check from the gate's parts: every part met → supported; a figure short of target → contradicted. */
export function verdictOf(status: GateStatus): Verdict {
  if (status.met) return 'supported';
  if (status.parts.some((p) => p.key === 'figure' && p.state === 'not_met')) return 'contradicted';
  return 'not_yet';
}

/** One assertion per part, worded with the difference and never blaming anyone. */
export function assertionsOf(status: GateStatus): Assertion[] {
  return status.parts.map((p) => ({ verdict: p.state === 'met' ? 'supported' : p.key === 'figure' && p.state === 'not_met' ? 'contradicted' : 'not_yet', text: `${p.label}: ${p.why}` }));
}

/**
 * What marking done does, before any case is written: the outcome and the task's next state.
 * - no description, and no gate or a gate asking for evidence → closed "not verified";
 * - no gate (with a description) → done, nothing checked;
 * - gate met → done (the reviewer can still reopen it); not met → awaiting evidence.
 */
export function markDoneOutcome(o: { hasGate: boolean; gateAsksEvidence: boolean; hasDescription: boolean; gateMet: boolean }): { outcome: MarkDoneResult['outcome']; state: TaskState } {
  if (!o.hasDescription && (!o.hasGate || o.gateAsksEvidence)) return { outcome: 'not_verified', state: 'not_verified' };
  if (!o.hasGate) return { outcome: 'done_unchecked', state: 'done' };
  return o.gateMet ? { outcome: 'done', state: 'done' } : { outcome: 'awaiting_evidence', state: 'awaiting_evidence' };
}
