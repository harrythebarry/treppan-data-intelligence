import { describe, expect, it } from 'vitest';
import type { Kpi, Lens, Signal } from '../../features/data/types';
import { breachCount, draftVerdict, fromInput, goalText, lensSummary, lensVerdict, monthLabels, toInput } from './goal';
import { labelSpot, labelWidth } from './lensChartLayout';
import { draftOf, goalForKpi, goalOf, inputOf, proposalName, resetsGoal, validateLens, objectiveFor, startGoal } from './lensForm';
import { isInHand, isOpen, matchesFilter, querySignals, signalActions, signalNumber, snoozeUntil, sortSignals, tomorrowInput } from './signals';
import { closedByDelete, mayChangeLens } from './useLensActions';

const pct: Kpi = { id: 'COLLECTIONS', label: 'Collections vs plan', domain: 'receivables', unit: 'pct', owner: 'Receivables', cert: 'certified', up: true, target: 90 };
const cash: Kpi = { id: 'FREE_CASH', label: 'Free cash', domain: 'cash', unit: 'aed', owner: 'Treasury', cert: 'certified', up: true };

const sig = (id: string, over: Partial<Signal> = {}): Signal => ({ id, lens: 'collections', kpi: 'COLLECTIONS', slice: 'Tréppan Tower', severity: 2, state: 'new', headline: `Signal ${id}`, since: '2026-11-14T08:00:00.000Z', loads: 1, owner: 'hana', ...over });

describe('how a lens goal reads', () => {
  it('writes the objective with its number in the KPI’s unit, or in words when it has no line', () => {
    expect(goalText({ op: 'min', value: 90 }, 'pct')).toBe('Objective: at least 90.0%');
    expect(goalText({ op: 'max', value: 190e6 }, 'aed')).toBe('Objective: at most AED 190.0M');
    expect(goalText({ op: 'norise' }, 'aed')).toBe('Objective: no rise three months running');
    expect(goalText({ op: 'none' }, 'pct')).toBe('No line on this KPI: the lens has its own check');
    expect(goalText({ op: 'min' }, 'pct')).toBe('Objective: at least …');
  });

  it('takes AED in millions in the form and keeps other units as typed', () => {
    expect(toInput(190e6, 'aed')).toBe('190');
    expect(fromInput('190', 'aed')).toBe(190e6);
    expect(fromInput('AED 12.5M', 'aed')).toBe(12.5e6);
    expect(fromInput('90%', 'pct')).toBe(90);
    expect(fromInput('ninety', 'pct')).toBeUndefined();
    expect(fromInput('', 'pct')).toBeUndefined();
  });

  it('labels six month ends ending in the load’s month, across a year end', () => {
    expect(monthLabels(6, '2026-11-21T06:10:00.000Z')).toEqual(['Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov']);
    expect(monthLabels(3, '2027-01-05T06:00:00.000Z')).toEqual(['Nov', 'Dec', 'Jan']);
  });

  it('says a running lens holds or is breached on the latest point, and anything else is not running', () => {
    const base: Pick<Lens, 'status' | 'holds' | 'goal'> = { status: 'active', holds: true, goal: { op: 'min', value: 90 } };
    expect(lensVerdict(base, { trend: [91, 82.5] })).toBe('breached');
    expect(lensVerdict(base, { trend: [82, 91] })).toBe('holds');
    expect(lensVerdict({ ...base, status: 'paused' }, { trend: [82, 91] })).toBe('not_running');
    expect(lensVerdict({ ...base, status: 'proposed' })).toBe('not_running');
    expect(lensVerdict({ ...base, holds: false })).toBe('breached');
    expect(lensVerdict({ ...base, goal: { op: 'none' }, holds: false }, { trend: [1, 2] })).toBe('breached');
  });

  it('counts breached months and says so to a screen reader', () => {
    const trend = [91, 90, 88, 87, 86.1, 82.5];
    expect(breachCount({ op: 'min', value: 90 }, trend)).toBe(4);
    expect(lensSummary(pct, trend, monthLabels(6, '2026-11-21'), { op: 'min', value: 90 }, 'breached')).toBe(
      'Collections vs plan, Jun to Nov, now 82.5%. Objective: at least 90.0%. 4 months breach it. Breached.',
    );
  });
});

describe('the signals list', () => {
  const list = [
    sig('a', { severity: 3, state: 'escalated', owner: 'rania', since: '2026-11-10T08:00:00.000Z' }),
    sig('b', { severity: 1, state: 'acknowledged' }),
    sig('c', { severity: 2, state: 'snoozed', owner: 'rania' }),
    sig('d', { severity: 2, state: 'dismissed', slice: 'Maimoon Gardens', lens: 'arrears', since: '2026-11-21T08:00:00.000Z' }),
    sig('e', { state: 'lens_removed' }),
  ];

  it('filters by state and by who it is assigned to, counting open as Home does (acknowledged has its own filter)', () => {
    expect(list.filter((s) => matchesFilter(s, 'open', 'rania')).map((s) => s.id)).toEqual(['a']);
    expect(list.filter((s) => matchesFilter(s, 'acknowledged', 'rania')).map((s) => s.id)).toEqual(['b']);
    expect(list.filter((s) => matchesFilter(s, 'mine', 'rania')).map((s) => s.id)).toEqual(['a', 'c']);
    expect(list.filter((s) => matchesFilter(s, 'snoozed', 'rania')).map((s) => s.id)).toEqual(['c']);
    expect(list.filter((s) => matchesFilter(s, 'removed', 'rania')).map((s) => s.id)).toEqual(['e']);
    expect(isOpen({ state: 'acknowledged' })).toBe(false);
    expect(isOpen({ state: 'escalated' })).toBe(true);
    expect(isInHand({ state: 'acknowledged' })).toBe(true);
    expect(isInHand({ state: 'snoozed' })).toBe(true);
    expect(isInHand({ state: 'dismissed' })).toBe(false);
  });

  it('writes a slice’s numbers in the signal’s own measure, never unitless under another KPI’s unit', () => {
    expect(signalNumber(78.4, 'pct', undefined)).toBe('78.4%');
    expect(signalNumber(11, 'aed', 'weeks covered')).toBe('11 weeks covered');
    expect(signalNumber(2.6, 'aed', 'AED M')).toBe('AED 2.6M');
  });

  it('narrows by severity, lens and company', () => {
    const companyOf = (s: string) => (s === 'Maimoon Gardens' ? 'Fakhruddin Properties' : 'Tréppan Developments');
    expect(querySignals(list, { filter: 'dismissed', company: 'Fakhruddin Properties' }, 'rania', companyOf).map((s) => s.id)).toEqual(['d']);
    expect(querySignals(list, { filter: 'open', severity: 3 }, 'rania', companyOf).map((s) => s.id)).toEqual(['a']);
    expect(querySignals(list, { filter: 'dismissed', lens: 'collections' }, 'rania', companyOf)).toEqual([]);
  });

  it('sorts by severity both ways, by date and by headline, without changing the list', () => {
    const before = list.map((s) => s.id);
    expect(sortSignals(list, 'severity')[0].id).toBe('a');
    expect(sortSignals(list, 'severity_asc')[0].severity).toBe(1);
    expect(sortSignals(list, 'newest')[0].id).toBe('d');
    expect(sortSignals(list, 'oldest')[0].id).toBe('a');
    expect(sortSignals(list, 'name').map((s) => s.id)).toEqual(['a', 'b', 'c', 'd', 'e']);
    expect(list.map((s) => s.id)).toEqual(before);
  });

  it('offers acknowledge on open signals, reopen on handled ones, and nothing on closed ones', () => {
    expect(signalActions('new')).toEqual({ acknowledge: true, dismiss: true, snooze: true, reopen: false });
    expect(signalActions('acknowledged')).toEqual({ acknowledge: false, dismiss: true, snooze: true, reopen: true });
    expect(signalActions('dismissed')).toEqual({ acknowledge: false, dismiss: false, snooze: false, reopen: true });
    expect(signalActions('lens_removed')).toEqual({ acknowledge: false, dismiss: false, snooze: false, reopen: false });
  });

  it('snoozes to a day’s first load and starts the date picker tomorrow', () => {
    expect(snoozeUntil('not a date')).toBeNull();
    expect(new Date(snoozeUntil('2026-12-01') as string).getHours()).toBe(6);
    const now = new Date(2026, 10, 30, 12).getTime();
    expect(tomorrowInput(now)).toBe('2026-12-01');
  });
});

describe('the lens form and rights', () => {
  it('requires a name without a figure, an objective, a KPI, a number for a line, and an audience', () => {
    const d = { ...draftOf(undefined, [], 'Rania Aziz'), groups: [] };
    expect(Object.keys(validateLens(d, undefined)).sort()).toEqual(['audience', 'kpi', 'name', 'objective', 'value']);
    const ok = { ...d, name: 'Collections watch', objective: 'Every project collects its plan', kpi: 'COLLECTIONS', op: 'min' as const, value: '90', groups: ['Project leads'] };
    expect(validateLens(ok, pct)).toEqual({});
    expect(validateLens({ ...ok, name: 'Collections at 90' }, pct).name).toMatch(/never a figure/);
    expect(validateLens({ ...ok, op: 'norise', value: '' }, pct)).toEqual({});
  });

  it('starts a goal from the KPI’s target and sends the KPI with its goal', () => {
    expect(goalForKpi(pct)).toEqual({ op: 'min', value: '90' });
    /* No target: keep a line on the KPI's good side and leave the number to type (never a silent "no line"). */
    expect(goalForKpi(cash)).toEqual({ op: 'min', value: '' });
    expect(goalForKpi({ up: false, unit: 'aed' })).toEqual({ op: 'max', value: '' });
    expect(goalOf({ op: 'max', value: '190' }, cash)).toEqual({ op: 'max', value: 190e6 });
    const d = { ...draftOf(undefined, [], 'Rania Aziz'), name: 'Runway', objective: 'Free cash covers commitments', kpi: 'FREE_CASH', op: 'min' as const, value: '190', tables: 'bank, ledger ' };
    const input = inputOf(d, cash);
    expect(input).toMatchObject({ kpi: 'FREE_CASH', goal: { op: 'min', value: 190e6 }, watches: { kpis: ['FREE_CASH'], tables: ['bank', 'ledger'] }, rule: { text: 'Free cash covers commitments', threshold: 190e6 } });
  });

  it('resets the goal when an edit switches the KPI or the unit changes, so no number crosses units', () => {
    expect(resetsGoal(cash, pct, true, true)).toBe(true);
    expect(resetsGoal(pct, { id: 'BUDGET_USED', unit: 'pct' }, true, true)).toBe(true);
    expect(resetsGoal(cash, pct, false, true)).toBe(true);
    expect(resetsGoal(pct, { id: 'BUDGET_USED', unit: 'pct' }, false, true)).toBe(false);
    expect(resetsGoal(pct, pct, true, true)).toBe(false);
    /* Editing Liquidity runway (AED) and choosing Collections vs plan (%) takes the new KPI's target, not 190. */
    const lens = { id: 'runway', name: 'Liquidity runway', objective: 'Free cash covers the next weeks', kind: 'threshold', slice: 'company', owner: 'Treasury', kpi: 'FREE_CASH', goal: { op: 'min' as const, value: 190e6 }, watches: { boards: [], kpis: ['FREE_CASH'], tables: [] }, audience: { groups: ['The KPI’s owner'], people: [] }, rule: { kind: 'threshold', text: 'Weeks covered' }, escalateAfterDays: 3 } as unknown as Lens;
    const d = { ...draftOf(lens, [cash], 'Rania Aziz'), kpi: 'COLLECTIONS', ...goalForKpi(pct) };
    expect(goalOf(d, pct)).toEqual({ op: 'min', value: 90 });
    expect(inputOf(d, pct, lens).watches.kpis).toEqual(['COLLECTIONS']);
  });

  it('gives a draft no verdict until its line has a number', () => {
    expect(draftVerdict({ op: 'max' }, { trend: [1, 2] })).toBeNull();
    expect(draftVerdict({ op: 'max', value: 1 }, { trend: [1, 2] })).toBe('breached');
    expect(draftVerdict({ op: 'none' }, { trend: [1, 2] })).toBe('holds');
  });

  it('names a lens proposed from a widget with no figure, writing a period in words', () => {
    expect(proposalName('Over 90 days', 'trend')).toBe('Over ninety days: trend');
    expect(proposalName('Payables due in 30 days', 'threshold')).toBe('Payables due in thirty days: threshold');
    expect(proposalName('Collections vs plan', 'trend')).toBe('Collections vs plan: trend');
    expect(proposalName('Top 5 buyers', 'trend')).not.toMatch(/\d/);
  });

  it('lets a manager or the creator change a lens, and names the signals a delete closes', () => {
    expect(mayChangeLens({ createdBy: 'hana' }, true, 'rania')).toBe(true);
    expect(mayChangeLens({ createdBy: 'yusuf' }, false, 'yusuf')).toBe(true);
    expect(mayChangeLens({ createdBy: 'hana' }, false, 'yusuf')).toBe(false);
    const closed = closedByDelete({ id: 'collections' }, [sig('a'), sig('b', { state: 'snoozed' }), sig('c', { state: 'dismissed' }), sig('d', { lens: 'other' })]);
    expect(closed.map((s) => s.id)).toEqual(['a', 'b']);
  });
});

describe('the objective’s label on a lens chart', () => {
  const box = { left: 8, right: 292, top: 14, bottom: 86 };
  it('moves away from the latest point when it sits on the line at the right', () => {
    /* Free cash: the last points sit on the dashed line at the right; the left end is clear above. */
    const pts = [201, 198, 196, 193, 191.2, 184.6].map((v, i) => ({ x: 8 + i * 56.8, y: 86 - (v - 180) * 3 }));
    const gy = 86 - (190 - 180) * 3;
    const spot = labelSpot(pts, gy, labelWidth('≥ AED 190.0M'), box);
    const last = pts[pts.length - 1];
    const covers = spot.anchor === 'end' && Math.abs(last.y - (spot.y - 4)) < 8;
    expect(covers).toBe(false);
  });
  it('stays inside the chart', () => {
    const spot = labelSpot([{ x: 8, y: 20 }, { x: 292, y: 20 }], 16, 40, box);
    expect(spot.y).toBeLessThanOrEqual(box.bottom);
  });
});

describe('what the engine says about a lens and a signal', () => {
  const lens = { status: 'active' as const, goal: { op: 'min' as const, value: 90 } };
  it('takes the engine’s verdict once it has checked the lens: it looks at every slice, the trend only at the group', () => {
    expect(lensVerdict({ ...lens, holds: false, checked: true }, { trend: [95, 96] })).toBe('breached');
    expect(lensVerdict({ ...lens, holds: false, checked: false }, { trend: [95, 96] })).toBe('holds');
  });
  it('never calls an opportunity a breach', () => {
    expect(lensVerdict({ ...lens, goal: { op: 'none' }, holds: false, checked: true, kind: 'opportunity' })).toBe('found');
    /* A new column in a source is a change to explain, not a breached line. */
    expect(lensVerdict({ ...lens, goal: { op: 'none' }, holds: false, checked: true, kind: 'quality' })).toBe('found');
  });
  it('writes a figure in the KPI’s unit, or in the signal’s own measure', () => {
    expect(signalNumber(475_536.2, 'aed', undefined)).toMatch(/^AED /);
    expect(signalNumber(236_149_818.1, 'aed', 'AED above the need')).toBe('AED 236.1M above the need');
    expect(signalNumber(11, 'aed', 'weeks covered')).toBe('11 weeks covered');
  });
});

describe('a lens started from a figure', () => {
  it('says what it checks, on the KPI’s good side', () => {
    expect(startGoal({ up: false, unit: 'aed' })).toEqual({ op: 'norise', value: '' });
    expect(startGoal({ up: true, unit: 'aed' })).toEqual({ op: 'min', value: '' }); // the person gives the line
    expect(startGoal({ up: true, unit: 'pct', target: 90 })).toEqual({ op: 'min', value: '90' });
    expect(objectiveFor('Receivables overdue', 'norise', 'project')).toBe('Every project’s receivables overdue does not rise three months running');
    expect(objectiveFor('Free cash', 'min', 'company')).toBe('Every company’s free cash stays at or above its line');
  });
});
