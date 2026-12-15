/* oxlint-disable eslint/no-constant-binary-expression -- carried over from Decision-Intelligence (not Fast Refresh or lint-clean by design) */
import type { Chart, ColumnMeta, Filters } from "./contracts";
import { formatCategory } from "./format";

/** Pure helpers that reshape a chart's rows for drawing. They never compute business totals. */

export const num = (v: unknown): number | null => {
  if (v === null || v === undefined || v === "") return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
};

export function meta(chart: Chart, column?: string | null): ColumnMeta | undefined {
  return column ? chart.data.column_metadata[column] : undefined;
}

export const columnLabel = (chart: Chart, column: string) =>
  meta(chart, column)?.label ?? column.replaceAll("_", " ");

/** The dimension id behind a column: the column metadata names it, else the column itself. */
export const dimensionOf = (chart: Chart, column: string) => meta(chart, column)?.dimension ?? column;

/** The catalogue measure behind a measure column. */
export function measureOf(chart: Chart, column?: string | null): string | undefined {
  const fallback = chart.request?.measures?.[0] ?? chart.measures[0]?.id;
  if (!column) return fallback;
  const m = meta(chart, column);
  return (
    m?.measure_id ??
    chart.measures.find((x) => x.id.toLowerCase() === column.toLowerCase())?.id ??
    fallback ??
    undefined
  );
}

export type Series = { key: string; label: string; column: string; values: (number | null)[] };
export type Pivot = { categories: unknown[]; labels: string[]; series: Series[]; ordinal?: boolean };

const firstNumber = (label: string) => {
  const match = /\d+(\.\d+)?/.exec(label);
  return match ? Number(match[0]) : null;
};

/**
 * Series values that are ranges ("1-30 days", "Over 90 days", "Not due") are put in their natural
 * order so that colour follows the bucket, not its size. Values without a number keep their
 * backend order, ahead of the ranges. Anything else keeps the backend order.
 */
export function ordinalOrder(values: string[]): { order: string[]; ordinal: boolean } {
  const numbered = values.filter((v) => firstNumber(v) !== null);
  if (numbered.length < 2 || values.length - numbered.length > 1) return { order: values, ordinal: false };
  const rank = (v: string) => (firstNumber(v) ?? 0) + (/^(over|more than|above|\d+\+)/i.test(v.trim()) ? 0.5 : 0);
  const sorted = [...numbered].sort((a, b) => rank(a) - rank(b));
  return { order: [...values.filter((v) => firstNumber(v) === null), ...sorted], ordinal: true };
}

/**
 * Stacked bars. With `series`, rows are long (x, series, one measure): pivot them, keeping the
 * backend's order of first appearance. Without it, each `y` column is one segment.
 */
export function pivot(chart: Chart): Pivot {
  const x = chart.x ?? chart.data.columns[0];
  const rows = chart.data.rows;
  const categories: unknown[] = [];
  const seen = new Set<string>();
  for (const row of rows) {
    const key = String(row[x] ?? "");
    if (!seen.has(key)) {
      seen.add(key);
      categories.push(row[x] ?? null);
    }
  }
  const labels = categories.map((c) => formatCategory(c, x, meta(chart, x)));
  const index = new Map(categories.map((c, i) => [String(c ?? ""), i]));
  if (chart.series) {
    const measure = chart.y[0];
    const order: unknown[] = [];
    const known = new Set<string>();
    for (const row of rows) {
      const s = String(row[chart.series] ?? "");
      if (!known.has(s)) {
        known.add(s);
        order.push(row[chart.series] ?? null);
      }
    }
    const ranked = ordinalOrder(order.map((s) => String(s ?? "")));
    const byLabel = new Map(order.map((s) => [String(s ?? ""), s]));
    const sortedOrder = ranked.order.map((k) => byLabel.get(k) ?? k);
    const series = sortedOrder.map((s) => ({
      key: String(s ?? ""),
      label: formatCategory(s, chart.series!, meta(chart, chart.series)),
      column: measure,
      values: categories.map(() => null as number | null),
    }));
    const byKey = new Map(series.map((s) => [s.key, s]));
    for (const row of rows) {
      const target = byKey.get(String(row[chart.series] ?? ""));
      const i = index.get(String(row[x] ?? ""));
      if (target && i !== undefined) target.values[i] = num(row[measure]);
    }
    return { categories, labels, series, ordinal: ranked.ordinal };
  }
  return {
    categories,
    labels,
    series: chart.y.map((column) => ({
      key: column,
      label: columnLabel(chart, column),
      column,
      values: categories.map((c) => {
        const row = rows.find((r) => String(r[x] ?? "") === String(c ?? ""));
        return row ? num(row[column]) : null;
      }),
    })),
  };
}

export type WaterfallStep = {
  label: string;
  raw: unknown;
  role: "opening" | "movement" | "closing";
  value: number;
  /** Invisible part of the stacked bar under (or above, below zero) the visible step. */
  offset: number;
  /** Visible part; negative when the step lies below zero. */
  size: number;
  /** When a step crosses zero, the part below zero. */
  below: number | null;
  start: number;
  end: number;
};

/**
 * Openings and closings stand on zero; a movement floats from the running total. Without an
 * opening (a project scope), the steps start from zero. Positive and negative parts stack apart.
 */
export function waterfall(chart: Chart): WaterfallStep[] {
  const x = chart.x ?? chart.data.columns[0];
  const y = chart.y[0];
  let running = 0;
  return chart.data.rows.map((row) => {
    const value = num(row[y]) ?? 0;
    const role = (String(row.bridge_role ?? "movement") as WaterfallStep["role"]) ?? "movement";
    const label = formatCategory(row[x], x, meta(chart, x));
    if (role === "opening" || role === "closing") {
      running = value;
      return { label, raw: row[x], role, value, offset: 0, size: value, below: null, start: 0, end: value };
    }
    const start = running;
    const end = running + value;
    running = end;
    const low = Math.min(start, end);
    const high = Math.max(start, end);
    const step = { label, raw: row[x], role: "movement" as const, value, start, end };
    if (low >= 0) return { ...step, offset: low, size: high - low, below: null };
    if (high <= 0) return { ...step, offset: high, size: low - high, below: null };
    return { ...step, offset: 0, size: high, below: low };
  });
}

/** Combo: columns named in `line` are lines on the second axis; the rest are bars. */
export function comboParts(chart: Chart) {
  const lines = (chart.line ?? []).filter((c) => chart.y.includes(c));
  const bars = chart.y.filter((c) => !lines.includes(c));
  return { bars, lines };
}

/** A clicked point becomes a Source request: the chart's filters, the clicked x and series value. */
export function pointTarget(
  chart: Chart,
  category: unknown,
  seriesKey?: string | null,
): { measure?: string; filters: Filters; period?: string | null } {
  const filters: Filters = { ...(chart.request?.filters ?? {}) };
  const x = chart.x;
  if (x && category !== undefined && category !== null && category !== "")
    filters[dimensionOf(chart, x)] = String(category);
  let measure = measureOf(chart);
  if (chart.series && seriesKey) filters[dimensionOf(chart, chart.series)] = seriesKey;
  else if (seriesKey && chart.y.includes(seriesKey)) measure = measureOf(chart, seriesKey);
  return { measure, filters, period: chart.request?.period ?? null };
}

/** The least settled sign-off state among a chart's measures. */
const SEVERITY = ["under_review", "draft", "projection", "reconciled", "certified"];
export function worstSignoff<T extends { state: string }>(items: (T | null | undefined)[]): T | undefined {
  return items
    .filter((s): s is T => !!s)
    .sort((a, b) => SEVERITY.indexOf(a.state) - SEVERITY.indexOf(b.state))[0];
}

export const isTimeColumn = (chart: Chart, column?: string | null) =>
  !!column && meta(chart, column)?.format === "date";

/**
 * Axis labels that all begin with the same words ("Fakhruddin Properties Development",
 * "Fakhruddin Properties Trading") lose those words on the axis, so the part that tells them
 * apart stays visible. Tooltips keep the full names.
 */
export function elideShared(labels: string[]): string[] {
  if (labels.length < 2) return labels;
  const words = labels.map((l) => l.split(" "));
  let shared = 0;
  while (words.every((w) => w.length > shared + 1 && w[shared] === words[0][shared])) shared++;
  const prefix = words[0].slice(0, shared).join(" ");
  if (shared === 0 || prefix.length < 10) return labels;
  return words.map((w) => "… " + w.slice(shared).join(" "));
}
