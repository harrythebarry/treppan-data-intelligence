/** Charts on what the data engine really sends: losses, gaps, a figure cut to part of the group, twelve months. */
import { afterEach, describe, expect, it } from 'vitest';
import type { Figure } from '../../../features/data/types';
import { mountNode, unmountAll } from '../../test/renderData';
import { deltaOf, fmt, summarize } from '../format';
import { BarChart } from './BarChart';
import { ColumnsChart } from './ColumnsChart';
import { KpiChart } from './KpiChart';
import { LineChart } from './LineChart';

afterEach(() => unmountAll());

const load = { id: 'l', at: '2026-11-17T00:00:00Z', label: '17 Nov 2026', stale: false };
const none = null as unknown as number;
const figure = (over: Partial<Figure>): Figure => ({ kpi: 'AR_OPEN', slice: 'Group', value: 5e6, prev: 4e6, trend: [], load, ...over });

describe('a KPI tile', () => {
  it('shows the engine’s change and what it compares with, not a subtraction of its own', () => {
    const host = mountNode(<KpiChart kpi={{ up: true }} data={{ kind: 'kpi', unit: 'aed', figure: figure({ change: -2e6, compareLabel: 'load of 10 Nov' }) }} />);
    expect(host.textContent).toContain('Down AED 2.0M');
    expect(host.textContent).toContain('vs load of 10 Nov');
  });

  it('says what a cut figure covers, and draws no change without an earlier figure', () => {
    const host = mountNode(<KpiChart kpi={{ up: true }} data={{ kind: 'kpi', unit: 'aed', figure: figure({ prev: none, change: null, within: ['Development'] }) }} />);
    expect(host.textContent).toContain('Development only');
    expect(host.querySelector('.di-kd')).toBeNull();
    expect(host.textContent).not.toMatch(/NaN|null/);
  });

  it('writes a dash for a figure the records do not give', () => {
    const host = mountNode(<KpiChart kpi={{ up: true }} data={{ kind: 'kpi', unit: 'pct', figure: figure({ value: none, prev: none, change: null }) }} />);
    expect(host.querySelector('.di-kv')?.textContent).toBe('–');
    expect(deltaOf({ value: 5, prev: none }, 'aed', true).text).toBe('–');
    expect(fmt(null, 'aed')).toBe('–');
  });
});

describe('charts with losses and gaps', () => {
  it('draws a negative bar back from zero, and a positive one forward from it', () => {
    const host = mountNode(<BarChart summary="s" data={{ kind: 'bar', unit: 'aed', selectable: false, rows: [{ label: 'Loss', value: -25 }, { label: 'Gain', value: 75 }] }} />);
    const [loss, gain] = [...host.querySelectorAll<HTMLElement>('.di-fill')].map((b) => b.style);
    expect([loss.insetInlineStart, loss.width]).toEqual(['0%', '25%']);
    expect([gain.insetInlineStart, gain.width]).toEqual(['25%', '75%']);
  });

  it('writes a column in its unit and hangs a negative one below the line', () => {
    const data = { kind: 'columns' as const, unit: 'aed' as const, labels: ['Oct', 'Nov'], values: [-1e6, 2e6] };
    const host = mountNode(<ColumnsChart summary={summarize('Net cash', data)} data={data} />);
    const [down, up] = [...host.querySelectorAll<HTMLElement>('.di-col i')].map((b) => b.style);
    expect([down.height, down.marginBottom]).toEqual(['35px', '0px']);
    expect([up.height, up.marginBottom]).toEqual(['70px', '35px']);
    expect(host.textContent).toContain('−AED 1.0M');
    expect(host.querySelector('[role="img"]')?.getAttribute('aria-label')).toBe('Net cash: Oct −AED 1.0M, Nov AED 2.0M.');
  });

  it('names only the latest, the highest and the lowest of many columns, and keeps every value for screen readers', () => {
    const labels = Array.from({ length: 12 }, (_, i) => `M${i + 1}`);
    const data = { kind: 'columns' as const, unit: 'aed' as const, labels, values: [5e6, 1e6, 5e6, 5e6, 9e6, 5e6, 5e6, 5e6, 5e6, 5e6, 5e6, 6e6] };
    const host = mountNode(<ColumnsChart summary={summarize('Sales', data)} data={data} />);
    expect([...host.querySelectorAll('.di-num')].map((n) => n.textContent)).toEqual(['1.0M', '9.0M', '6.0M']);
    expect(host.querySelector('[role="img"]')?.getAttribute('aria-label')).toContain('M3 AED 5.0M');
  });

  it('breaks a line at a gap instead of drawing it to zero, and thins twelve labels keeping the latest', () => {
    const labels = Array.from({ length: 12 }, (_, i) => `M${i + 1}`);
    const values = [1, 2, 3, none, 5, none, 7, 8, 9, 10, 11, 12];
    const host = mountNode(<LineChart summary="s" data={{ kind: 'line', unit: 'count', labels, series: [{ name: 'A', values, tone: 'viz1' }] }} />);
    expect(host.querySelectorAll('polyline')).toHaveLength(2);
    expect(host.querySelectorAll('circle')).toHaveLength(1);
    expect(host.innerHTML).not.toContain('NaN');
    const shown = [...host.querySelectorAll('text')].map((t) => t.textContent).filter((t) => t?.startsWith('M'));
    expect(shown).toEqual(['M2', 'M4', 'M6', 'M8', 'M10', 'M12']);
  });
});
