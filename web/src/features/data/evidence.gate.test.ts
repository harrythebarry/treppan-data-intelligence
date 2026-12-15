import { describe, expect, it } from 'vitest';
import { assertionsOf, figureText, gateStatus, isClosed, markDoneOutcome, reaches, relation, verdictOf } from './evidence.gate';
import type { TaskKpi } from './evidence.repository';

const kpi = (over: Partial<TaskKpi> = {}): TaskKpi => ({ kpi: 'COLLECTIONS', slice: 'Tréppan Tower', direction: 'up', visible: true, label: 'Collections vs plan', unit: 'pct', target: 90, now: 82, ...over });

describe('the evidence gate rules', () => {
  it('meets the figure part of a task still worked on only when the latest two loads both reach the target', () => {
    const met = gateStatus({ gate: { figure: true, evidence: false }, kpi: kpi(), facts: { latest: 91, previous: 90.5, target: 90 }, evidenceFound: false });
    expect(met.parts[0]).toMatchObject({ key: 'figure', state: 'met', label: 'Collections vs plan reaches its target' });
    expect(met.parts[0].why).toBe('91.0% on two loads that agree · target ≥ 90.0%');
    expect(met.met).toBe(true);
    const one = gateStatus({ gate: { figure: true, evidence: false }, kpi: kpi(), facts: { latest: 91, previous: 84, target: 90 }, evidenceFound: false });
    expect(one.parts[0].state).toBe('waiting');
    expect(one.met).toBe(false);
    expect(one.parts[0].why).toBe('91.0% on the latest load · mark the task done, or another load has to agree · target ≥ 90.0%');
    const short = gateStatus({ gate: { figure: true, evidence: false }, kpi: kpi(), facts: { latest: 82, previous: 84, target: 90 }, evidenceFound: false });
    expect(short.parts[0]).toMatchObject({ state: 'not_met', why: '82.0% now · target ≥ 90.0%' });
  });

  it('meets the figure part of a task marked done when one load after it was raised reaches the target', () => {
    const done = { gate: { figure: true, evidence: false }, kpi: kpi(), evidenceFound: false, done: true };
    const met = gateStatus({ ...done, facts: { latest: 91, previous: 84, target: 90 } });
    expect(met.parts[0]).toMatchObject({ state: 'met', why: '91.0% on the latest load · target ≥ 90.0%' });
    expect(gateStatus({ ...done, facts: { latest: 82, previous: 91, target: 90 } }).parts[0].state).toBe('not_met');
  });

  it('reads a downward target the other way', () => {
    expect(reaches(37, 40, 'down')).toBe(true);
    expect(reaches(41, 40, 'down')).toBe(false);
    expect(relation('down')).toBe('≤');
    const s = gateStatus({ gate: { figure: true, evidence: false }, kpi: kpi({ direction: 'down', unit: 'count', label: 'Unreconciled bank lines' }), facts: { latest: 37, previous: 52, target: 40 }, evidenceFound: false });
    expect(s.parts[0]).toMatchObject({ state: 'waiting' });
  });

  it('never writes the figure for a reader outside its access, but still judges it', () => {
    const s = gateStatus({ gate: { figure: true, evidence: false }, kpi: { kpi: 'COLLECTIONS', slice: 'Group', direction: 'up', visible: false }, facts: { latest: 95, previous: 94, target: 90 }, evidenceFound: false });
    expect(s.parts[0]).toEqual({ key: 'figure', label: 'The tagged KPI reaches its target', state: 'met', why: 'Outside your data access' });
    expect(JSON.stringify(s)).not.toMatch(/\d+\.\d%/);
  });

  it('asks for a tagged KPI, a description and the reviewer when those parts are chosen', () => {
    const s = gateStatus({ gate: { figure: true, evidence: true, reviewer: 'rania' }, evidenceFound: false, reviewerName: 'Rania Aziz', readerIsReviewer: true });
    expect(s.parts.map((p) => [p.key, p.state, p.why])).toEqual([
      ['figure', 'not_met', 'No KPI is tagged: tag one, or take this part out of the gate'],
      ['evidence', 'not_met', 'No description of what to look for'],
      ['reviewer', 'waiting', 'Waiting for you'],
    ]);
    expect(s.missing).toHaveLength(3);
    const done = gateStatus({ gate: { figure: false, evidence: true, reviewer: 'rania' }, description: { where: 'Bank lines' }, evidenceFound: true, accepted: { by: 'rania' }, reviewerName: 'Rania Aziz', acceptedWhen: '2 Dec' });
    expect(done.met).toBe(true);
    expect(done.parts.map((p) => p.why)).toEqual(['Found in: Bank lines', 'Accepted by Rania Aziz, 2 Dec']);
  });

  it('is never met with no parts', () => {
    expect(gateStatus({ gate: { figure: false, evidence: false }, evidenceFound: true }).met).toBe(false);
  });

  it('decides what Mark done does: not verified, unchecked, done or awaiting evidence', () => {
    expect(markDoneOutcome({ hasGate: false, gateAsksEvidence: false, hasDescription: false, gateMet: false })).toEqual({ outcome: 'not_verified', state: 'not_verified' });
    expect(markDoneOutcome({ hasGate: true, gateAsksEvidence: true, hasDescription: false, gateMet: false })).toEqual({ outcome: 'not_verified', state: 'not_verified' });
    expect(markDoneOutcome({ hasGate: false, gateAsksEvidence: false, hasDescription: true, gateMet: false })).toEqual({ outcome: 'done_unchecked', state: 'done' });
    expect(markDoneOutcome({ hasGate: true, gateAsksEvidence: false, hasDescription: false, gateMet: true })).toEqual({ outcome: 'done', state: 'done' });
    expect(markDoneOutcome({ hasGate: true, gateAsksEvidence: true, hasDescription: true, gateMet: false })).toEqual({ outcome: 'awaiting_evidence', state: 'awaiting_evidence' });
  });

  it('turns the parts into a verdict and assertions: a figure short of target contradicts', () => {
    const short = gateStatus({ gate: { figure: true, evidence: true }, kpi: kpi(), facts: { latest: 82, previous: 84, target: 90 }, description: { where: 'Bank lines' }, evidenceFound: true });
    expect(verdictOf(short)).toBe('contradicted');
    expect(assertionsOf(short).map((a) => a.verdict)).toEqual(['contradicted', 'supported']);
    const waiting = gateStatus({ gate: { figure: false, evidence: true }, description: { where: 'Mail' }, evidenceFound: false });
    expect(verdictOf(waiting)).toBe('not_yet');
  });

  it('writes figures as the Data app does, and knows the closed states', () => {
    expect(figureText(41.3e6, 'aed')).toBe('AED 41.3M');
    expect(figureText(212_000, 'aed')).toBe('AED 212K');
    expect(figureText(64, 'days')).toBe('64 days');
    expect(figureText(Number.NaN, 'pct')).toBe('–');
    expect(['done', 'done_override', 'verified', 'not_verified'].every((s) => isClosed(s as never))).toBe(true);
    expect(isClosed('awaiting_evidence')).toBe(false);
  });
});
