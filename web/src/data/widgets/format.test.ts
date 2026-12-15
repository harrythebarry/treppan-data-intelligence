import { describe, expect, it } from 'vitest';
import { aed, deltaOf, fmt, summarize } from './format';

describe('writing figures', () => {
  it('writes AED in millions, thousands or exactly', () => {
    expect(aed(184.6e6)).toBe('AED 184.6M');
    expect(aed(-6.2e6)).toBe('−AED 6.2M');
    expect(aed(212_000)).toBe('AED 212K');
    expect(aed(1_120_000, true)).toBe('AED 1,120,000');
  });

  it('writes each unit', () => {
    expect(fmt(82.54, 'pct')).toBe('82.5%');
    expect(fmt(64.2, 'days')).toBe('64 days');
    expect(fmt(37, 'count')).toBe('37');
    expect(fmt(Number.NaN, 'count')).toBe('–');
  });

  it('says whether a change is good news, by the KPI’s direction', () => {
    expect(deltaOf({ value: 82.5, prev: 86.1 }, 'pct', true)).toEqual({ text: '3.6 pts', good: false, rising: false });
    expect(deltaOf({ value: 37, prev: 52 }, 'count', false)).toEqual({ text: '15', good: true, rising: false });
  });

  it('summarises a chart for screen readers', () => {
    expect(summarize('Collections by project', { kind: 'bar', unit: 'pct', target: 90, selectable: true, rows: [{ label: 'A', value: 78.4 }, { label: 'B', value: 95.2 }] })).toBe(
      'Collections by project: 2 bars against 90.0%; lowest A at 78.4%, highest B at 95.2%.',
    );
    expect(summarize('Close', { kind: 'list', items: [], done: 2, total: 6 })).toBe('Close: 2 of 6 done.');
  });
});
