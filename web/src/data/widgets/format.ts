/**
 * How figures are written: AED in millions or thousands, percentages to one place, days and counts whole.
 * Pure functions (tested); every chart and sheet uses them so a figure reads the same everywhere.
 */
import type { Figure, Unit, WidgetData } from '../../features/data/types';

const MINUS = '−';

export function aed(v: number, exact = false): string {
  const s = v < 0 ? MINUS : '';
  const a = Math.abs(v);
  if (exact) return `${s}AED ${Math.round(a).toLocaleString('en-GB')}`;
  if (a >= 1e6) return `${s}AED ${(a / 1e6).toFixed(1)}M`;
  if (a >= 1e3) return `${s}AED ${Math.round(a / 1e3)}K`;
  return `${s}AED ${Math.round(a)}`;
}

export function fmt(v: number, unit: Unit): string {
  if (!Number.isFinite(v)) return '–';
  if (unit === 'aed') return aed(v);
  if (unit === 'pct') return `${v.toFixed(1)}%`;
  if (unit === 'days') return `${Math.round(v)} days`;
  return String(Math.round(v));
}

/** The change on the last load: its size in the KPI's unit, its direction, and whether it is good news. */
export function deltaOf(figure: Pick<Figure, 'value' | 'prev'>, unit: Unit, up: boolean): { text: string; good: boolean; rising: boolean } {
  const d = figure.value - figure.prev;
  const a = Math.abs(d);
  const text = unit === 'pct' ? `${a.toFixed(1)} pts` : unit === 'aed' ? aed(a) : unit === 'days' ? `${Math.round(a)} days` : String(Math.round(a));
  return { text, good: d === 0 ? true : d > 0 === up, rising: d >= 0 };
}

/** A short sentence describing what a widget shows, for screen readers (role="img" + aria-label). */
export function summarize(title: string, data: WidgetData): string {
  switch (data.kind) {
    case 'kpi':
      return `${title}: ${fmt(data.figure.value, data.unit)}, previously ${fmt(data.figure.prev, data.unit)}${data.figure.target !== undefined ? `, target ${fmt(data.figure.target, data.unit)}` : ''}.`;
    case 'bar': {
      if (!data.rows.length) return `${title}: no rows.`;
      const sorted = [...data.rows].sort((a, b) => a.value - b.value);
      return `${title}: ${data.rows.length} bars${data.target !== undefined ? ` against ${fmt(data.target, data.unit)}` : ''}; lowest ${sorted[0].label} at ${fmt(sorted[0].value, data.unit)}, highest ${sorted[sorted.length - 1].label} at ${fmt(sorted[sorted.length - 1].value, data.unit)}.`;
    }
    case 'line':
      return `${title}, ${data.labels[0]} to ${data.labels[data.labels.length - 1]}: ${data.series.map((s) => `${s.name} from ${fmt(s.values[0], data.unit)} to ${fmt(s.values[s.values.length - 1], data.unit)}`).join('; ')}${data.target !== undefined ? `; target ${fmt(data.target, data.unit)}` : ''}.`;
    case 'columns':
      return `${title}: ${data.labels.map((l, i) => `${l} ${data.values[i]}`).join(', ')}.`;
    case 'table':
      return `${title}: a table of ${data.rows.length} rows.`;
    case 'list':
      return `${title}: ${data.done} of ${data.total} done.`;
    case 'checklist':
      return `${title}: ${data.items.filter((i) => i.state === 'done').length} of ${data.items.length} done.`;
  }
}
