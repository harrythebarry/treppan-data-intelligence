import { describe, expect, it } from 'vitest';
import { CASES } from '../../features/data/mock/seed';
import { caseCounts, caseStatus, dayLabel, daysLate, filterCases, isCaseFilter, primaryDecision, whenLabel } from './labels';
import { fromInput, toInput, unitWord } from './task/target';

describe('Evidence’s words and small rules', () => {
  it('leads with the decision the verdict calls for', () => {
    expect(primaryDecision('supported')).toBe('accept');
    expect(primaryDecision('not_yet')).toBe('wait');
    expect(primaryDecision('contradicted')).toBe('correct');
    expect(primaryDecision('cannot_check')).toBe('confirm');
  });

  it('filters the queue by tasks done, claims and AI work, and counts each', () => {
    expect(filterCases(CASES, 'claims').map((c) => c.id)).toEqual(['claim92', 'rera']);
    expect(filterCases(CASES, 'ai').map((c) => c.id)).toEqual(['ai-mashreq']);
    expect(caseCounts(CASES)).toEqual({ all: 5, tasks: 2, claims: 2, ai: 1 });
    expect(isCaseFilter('claims')).toBe(true);
    expect(isCaseFilter('nope')).toBe(false);
  });

  it('says a case’s status from its decision, in words that do not depend on who reads it', () => {
    expect(caseStatus({})).toBe('Open');
    expect(caseStatus({ overrideRequest: { by: 'yousef', reason: 'Signed plans', at: '' } })).toBe('Open · asked to close it anyway');
    expect(caseStatus({ decision: { what: 'wait', by: 'rania', at: '' } })).toBe('Waiting for the figure');
    expect(caseStatus({ decision: { what: 'override', by: 'karim', at: '' } })).toBe('Accepted anyway, with a reason');
    expect(caseStatus({ decision: { what: 'reopen', by: 'karim', at: '' } })).toBe('Reopened, with a reason');
    for (const what of ['accept', 'wait', 'more', 'correct', 'confirm', 'reopen', 'override'] as const) expect(caseStatus({ decision: { what, by: 'x', at: '' } })).not.toMatch(/\byour?\b/i);
  });

  it('counts days overdue, not for a closed task', () => {
    const now = Date.parse('2026-12-08T12:00:00Z');
    expect(daysLate('2026-12-05', now, false)).toBe(3);
    expect(daysLate('2026-12-05', now, true)).toBe(0);
    expect(daysLate('2026-12-12', now, false)).toBe(0);
    expect(dayLabel('2026-12-05')).toBe('5 Dec 2026');
    // A moment is in the reader's own time, as the rest of the app shows it: not in UTC.
    const at = new Date(2026, 11, 16, 0, 7);
    expect(dayLabel(at.toISOString())).toBe('16 Dec 2026');
    expect(whenLabel(at.toISOString())).toBe('16 Dec, 00:07');
  });

  it('reads a target as typed: AED in millions, percentages as they are', () => {
    expect(fromInput('41.3', 'aed')).toBe(41.3e6);
    expect(fromInput('90%', 'pct')).toBe(90);
    expect(fromInput('1,200', 'count')).toBe(1200);
    expect(Number.isNaN(fromInput('ninety', 'pct'))).toBe(true);
    expect(toInput(41.3e6, 'aed')).toBe('41.3');
    expect(toInput(undefined, 'pct')).toBe('');
    expect(unitWord('aed')).toBe('AED M');
  });
});
