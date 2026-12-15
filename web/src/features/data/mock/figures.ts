import { canExport } from '../access';
import { DataError } from '../errors';
import type { FiguresRepository } from '../figures.repository';
import type { Figure, Filters, Id, Widget, WidgetData } from '../types';
import * as S from './seed';
import type { MockStore } from './store';

/** Widgets made for a tracked task's figure ("w-tracked-FIN-41"): the one figure the tracked exception opens. */
export const TRACKED_WIDGET_PREFIX = 'w-tracked-';

export function widgetOf(store: MockStore, id: Id): Widget {
  if (id.startsWith(TRACKED_WIDGET_PREFIX)) {
    const task = store.tasks.find((t) => t.id === id.slice(TRACKED_WIDGET_PREFIX.length));
    if (!task) throw new DataError('not_found');
    const k = store.kpi(task.kpi);
    return { id, type: 'kpi', kpi: k.id, title: `${k.label}, ${task.slice}`, request: { kpi: k.id, slice: task.slice }, route: 'certified', domain: k.domain };
  }
  const w = S.WIDGETS.find((x) => x.id === id);
  if (!w) throw new DataError('not_found');
  return w;
}

/** The slice a widget's figure is on; grouped widgets need the whole KPI ("Group"). */
export const sliceOf = (w: Widget): string => (w.request.groupBy ? 'Group' : (w.request.slice ?? 'Group'));

export function figureOf(store: MockStore, kpi: Id, slice = 'Group'): Figure {
  store.assertSees(kpi, slice);
  const k = S.KPI_SEED.find((x) => x.id === kpi);
  if (!k) throw new DataError('not_found');
  const s = slice === 'Group' ? null : S.SLICE_FIGURES.find((f) => f.kpi === kpi && f.slice === slice);
  const base = s ?? k;
  const target = s?.target ?? k.target;
  return { kpi, slice, value: base.value, prev: base.prev, trend: [...base.trend], load: S.LOAD, ...(target !== undefined ? { target } : {}) };
}

function projects(f: Filters) {
  return S.PROJECTS.filter((p) => (!f.company || f.company === 'All' || p.company === f.company) && (!f.project || f.project === 'All' || p.name === f.project));
}

/** What a widget draws, computed from the sample (code, never a model). */
export function dataOf(store: MockStore, w: Widget, f: Filters = {}): WidgetData {
  store.assertSees(w.kpi, sliceOf(w));
  const k = store.kpi(w.kpi);
  const oct = f.period === 'Oct';
  switch (w.type) {
    case 'kpi':
      return { kind: 'kpi', unit: k.unit, figure: figureOf(store, w.kpi, sliceOf(w)) };
    case 'bar': {
      if (w.request.groupBy === 'company') {
        const by = new Map<string, number[]>();
        S.PROJECTS.forEach((p) => by.set(p.company, [...(by.get(p.company) ?? []), oct ? p.oct : p.nov]));
        const rows = [...by.entries()].map(([label, vs]) => ({ label, value: Math.round((vs.reduce((a, b) => a + b, 0) / vs.length) * 10) / 10 }));
        return { kind: 'bar', unit: 'pct', rows, target: k.target, selectable: false };
      }
      const compare = w.request.compare === 'last_year' || f.compare === 'last_year';
      const rows = projects(f).map((p) => ({ label: p.name, value: oct ? p.oct : p.nov, ...(compare ? { compare: Math.round(((oct ? p.oct : p.nov) - 3.2) * 10) / 10 } : {}) }));
      return { kind: 'bar', unit: 'pct', rows, target: k.target, selectable: true, note: compare ? 'Muted: same month last year.' : undefined };
    }
    case 'line':
      return {
        kind: 'line',
        unit: 'pct',
        labels: S.MONTHS,
        series: [
          { name: 'Group', values: [91, 90, 89, 88, 86.1, 82.5], tone: 'viz4' },
          { name: 'Tréppan Tower', values: [93, 92, 90, 88, 84, 78.4], tone: 'viz1' },
        ],
        target: k.target,
      };
    case 'columns': {
      const c = S.COLUMNS[w.id] ?? { labels: [], values: [] };
      return { kind: 'columns', unit: 'count', labels: c.labels, values: c.values };
    }
    case 'table': {
      if (w.kpi === 'NET_VAT') {
        return {
          kind: 'table',
          rowKey: 'entity',
          columns: [{ key: 'entity', label: 'Entity' }, { key: 'period', label: 'Period' }, { key: 'net', label: 'Net VAT', align: 'end', format: 'aed' }, { key: 'state', label: 'Return' }, { key: 'why', label: 'Why' }],
          rows: S.VAT_RETURNS.map((r) => ({ ...r })),
        };
      }
      const names = new Set(projects(f).map((p) => p.name));
      const rows = S.OVERDUE.filter((r) => names.has(r.project) && (!f.cross || r.project === f.cross)).map((r) => ({ ...r }));
      return {
        kind: 'table',
        rowKey: 'unit',
        columns: [
          { key: 'unit', label: 'Unit' },
          { key: 'project', label: 'Project' },
          { key: 'due', label: 'Due' },
          { key: 'days', label: 'Days overdue', align: 'end', format: 'days_tag' },
          { key: 'amount', label: 'Amount', align: 'end', format: 'aed_exact' },
          { key: 'status', label: 'Status' },
        ],
        rows,
        note: f.cross ? `Filtered to ${f.cross}` : undefined,
      };
    }
    case 'list': {
      const tone = (s: string) => (s === 'Closed' ? 'green' : s === 'Late' ? 'amber' : 'gray') as 'green' | 'amber' | 'gray';
      const done = S.ENTITIES.filter((e) => e.state === 'Closed').length;
      return { kind: 'list', items: S.ENTITIES.map((e) => ({ name: e.name, state: e.state, tone: tone(e.state), note: e.note })), done, total: S.ENTITIES.length, note: 'working day 2 of 5 · due 5 Dec' };
    }
    case 'checklist':
      return { kind: 'checklist', items: S.CHECKLIST.map((c) => ({ ...c })) };
  }
}

export function createMockFiguresRepository(store: MockStore): FiguresRepository {
  return {
    kpis: () => store.read(() => S.KPI_SEED.map((k) => store.kpi(k.id))),
    kpi: (id) => store.read(() => store.kpi(id)),
    figure: (kpi, slice) => store.read(() => figureOf(store, kpi, slice)),
    widgets: () => store.read(() => S.WIDGETS),
    widget: (id) => store.read(() => widgetOf(store, id)),
    widgetData: (id, filters) => store.read(() => dataOf(store, widgetOf(store, id), filters)),
    dimensions: () =>
      store.read(() => ({
        periods: [
          { id: 'Nov', label: 'November 2026' },
          { id: 'Oct', label: 'October 2026' },
        ],
        companies: [...new Set(S.PROJECTS.map((p) => p.company))],
        projects: S.PROJECTS.map((p) => ({ name: p.name, company: p.company })),
      })),
    figureEvidence: (kpi, slice = 'Group') =>
      store.read(() => {
        const k = store.kpi(kpi);
        const seen = store.sees(kpi, slice);
        const tx = seen && (kpi === 'COLLECTIONS' || kpi === 'AR_OVERDUE') ? S.OVERDUE.filter((r) => slice === 'Group' || r.project === slice).slice(0, 4) : [];
        const rooms = store.rooms.filter((r) => !r.deletedAt && r.kpi === kpi && r.members.some((m) => m.person === store.me));
        const cases = store.cases.filter((c) => c.task && store.tasks.find((t) => t.id === c.task)?.kpi === kpi);
        const hiddenRooms = store.rooms.filter((r) => !r.deletedAt && r.kpi === kpi).length - rooms.length;
        return {
          kpi: k,
          slice,
          definition: `${k.label} on the active load, ${k.unit === 'pct' ? 'as a percentage' : k.unit === 'aed' ? 'in the reporting currency' : k.unit === 'days' ? 'in days' : 'as a count'}, for the companies and projects your access covers.`,
          load: S.LOAD,
          signedOffBy: k.cert === 'certified' ? k.owner : undefined,
          ...(seen ? { figure: figureOf(store, kpi, slice) } : {}),
          transactions: tx.map((r) => ({ ref: r.unit, where: r.project, amount: r.amount, note: r.status })),
          around: [
            ...rooms.map((r) => ({ kind: 'room' as const, id: r.id, title: r.title })),
            ...(seen ? cases.map((c) => ({ kind: 'case' as const, id: c.id, title: c.subject })) : []),
          ],
          hiddenCount: Math.max(0, hiddenRooms) + (seen ? 0 : cases.length),
        };
      }),
    exportWidget: (id, filters) =>
      store.read(() => {
        const w = widgetOf(store, id);
        if (!canExport(store.access(), store.kpi(w.kpi))) throw new DataError('out_of_scope', 'Export needs View and export access on this figure’s domain.');
        const d = dataOf(store, w, filters);
        const lines: string[] = [];
        if (d.kind === 'kpi') lines.push('slice,value,previous', `${d.figure.slice},${d.figure.value},${d.figure.prev}`);
        else if (d.kind === 'bar') lines.push('label,value', ...d.rows.map((r) => `"${r.label}",${r.value}`));
        else if (d.kind === 'line') lines.push(['series', ...d.labels].join(','), ...d.series.map((s) => [`"${s.name}"`, ...s.values].join(',')));
        else if (d.kind === 'columns') lines.push('label,value', ...d.labels.map((l, i) => `"${l}",${d.values[i]}`));
        else if (d.kind === 'table') lines.push(d.columns.map((c) => c.label).join(','), ...d.rows.map((r) => d.columns.map((c) => JSON.stringify(r[c.key] ?? '')).join(',')));
        else if (d.kind === 'list') lines.push('name,state,note', ...d.items.map((i) => `"${i.name}",${i.state},"${i.note ?? ''}"`));
        else lines.push('item,owner,due,state', ...d.items.map((i) => `"${i.title}",${i.owner},${i.due},${i.state}`));
        const who = store.persona.name;
        const stamp = store.iso().slice(0, 10);
        store.audit('widget.exported', { type: 'widget', id });
        return { filename: `${id}-${stamp}.csv`, mime: 'text/csv', content: [`# Exported by ${who} on ${stamp}; cut to their data access`, ...lines].join('\n') };
      }),
  };
}
