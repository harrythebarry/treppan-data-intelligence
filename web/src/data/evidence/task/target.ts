/**
 * The KPI tag's target as the person types it: AED in millions, percentages and counts as they read. Pure (tested).
 */
import type { Unit } from '../../../features/data/types';

/** What the target field is in ("AED M", "%"). */
export function unitWord(unit: Unit): string {
  if (unit === 'aed') return 'AED M';
  if (unit === 'pct') return '%';
  if (unit === 'days') return 'days';
  return 'count';
}

/** A target value as the field shows it. */
export function toInput(value: number | undefined, unit: Unit): string {
  if (value === undefined || !Number.isFinite(value)) return '';
  if (unit === 'aed') return String(Math.round((value / 1e6) * 100) / 100);
  return String(value);
}

/** The field's text as a target value; NaN when it is not a number. */
export function fromInput(text: string, unit: Unit): number {
  const t = text.trim().replace(/,/g, '').replace(/%$/, '');
  if (!t || !/^-?\d+(\.\d+)?$/.test(t)) return Number.NaN;
  const n = Number(t);
  return unit === 'aed' ? n * 1e6 : n;
}
