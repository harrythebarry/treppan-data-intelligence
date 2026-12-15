import { afterEach, describe, expect, it } from 'vitest';
import type { Figure, Kpi } from '../../features/data/types';
import { mountNode, unmountAll } from '../test/renderData';
import { LensOnKpi } from './LensOnKpi';

afterEach(unmountAll);

const kpi: Kpi = { id: 'COLLECTIONS', label: 'Collections vs plan', domain: 'receivables', unit: 'pct', owner: 'Receivables', cert: 'certified', up: true, target: 90 };
const figure: Figure = { kpi: 'COLLECTIONS', slice: 'Group', value: 82.5, prev: 86.1, trend: [91, 90, 88, 87, 86.1, 82.5], load: { id: 'l', at: '2026-11-21T06:10:00.000Z', label: '21 Nov 2026, 06:10', stale: false } };

describe('LensOnKpi, the KPI widget with its lens drawn on it', () => {
  it('draws the objective as a dashed labelled line, shades the breach side and marks breached months', () => {
    const host = mountNode(<LensOnKpi kpi={kpi} figure={figure} goal={{ op: 'min', value: 90 }} verdict="breached" slice="By project" />);
    const fig = host.querySelector('figure.di-lz')!;
    expect(fig.querySelector('.di-lz-l')?.textContent).toBe('Collections vs plan');
    expect(fig.querySelector('.di-kv')?.textContent).toBe('82.5%');
    expect(fig.querySelector('.di-kd')?.textContent).toContain('3.6 pts');
    expect(fig.querySelector('.di-kd')?.className).toContain('di-down');
    expect(fig.querySelector('.di-lz-goal')).toBeTruthy();
    expect(fig.querySelector('.di-lz-gt')?.textContent).toBe('≥ 90.0%');
    const goalY = Number(fig.querySelector('.di-lz-goal')?.getAttribute('y1'));
    const zone = fig.querySelector('.di-lz-zone')!;
    expect(Number(zone.getAttribute('y'))).toBeCloseTo(goalY);
    expect(fig.querySelectorAll('[data-breach="true"]')).toHaveLength(4);
    expect(fig.querySelectorAll('.di-lz-pt')).toHaveLength(6);
    expect(fig.textContent).toContain('Breached');
    expect(fig.getAttribute('data-verdict')).toBe('breached');
    expect(fig.querySelector('figcaption')?.textContent).toBe('Objective: at least 90.0% · By project · 4 months in breach');
    expect(fig.querySelector('svg')?.getAttribute('role')).toBe('img');
    expect(fig.querySelector('svg')?.getAttribute('aria-label')).toBe('Collections vs plan, Jun to Nov, now 82.5%. Objective: at least 90.0%. 4 months breach it. Breached.');
  });

  it('shades above the line for a maximum, and says it holds in words', () => {
    const host = mountNode(<LensOnKpi kpi={{ ...kpi, up: false }} figure={figure} goal={{ op: 'max', value: 95 }} verdict="holds" />);
    const zone = host.querySelector('.di-lz-zone')!;
    expect(Number(zone.getAttribute('y'))).toBeLessThan(Number(host.querySelector('.di-lz-goal')?.getAttribute('y1')));
    expect(host.querySelectorAll('[data-breach="true"]')).toHaveLength(0);
    expect(host.textContent).toContain('Holds');
  });

  it('draws no line for a data-quality lens and no line but marked rises for "no rise"', () => {
    const none = mountNode(<LensOnKpi kpi={kpi} figure={figure} goal={{ op: 'none' }} verdict="not_running" />);
    expect(none.querySelector('.di-lz-goal')).toBeNull();
    expect(none.querySelector('.di-lz-zone')).toBeNull();
    expect(none.textContent).toContain('Not running');
    expect(none.querySelector('figcaption')?.textContent).toBe('No line on this KPI: the lens has its own check');
    const rising = mountNode(<LensOnKpi kpi={kpi} figure={{ ...figure, trend: [1, 2, 3, 4, 5, 4] }} goal={{ op: 'norise' }} />);
    expect(rising.querySelector('.di-lz-goal')).toBeNull();
    expect(rising.querySelectorAll('[data-breach="true"]')).toHaveLength(2);
    expect(rising.querySelector('.di-tag')).toBeNull();
  });
});
