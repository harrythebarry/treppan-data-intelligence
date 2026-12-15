import type { DrillInfo, FilterOptions, PageFilters } from "./contracts";

/** Pure helpers for time slicing, page filters and drill-down. They never compute figures. */

/** A dimension filter beyond business, entity and project: where.customer_segment=Investor. */
export const WHERE = "where.";

const TIME_KEYS = ["period", "date_from", "date_to"] as const;

/**
 * The page filters one figure is drawn with. While the page shows the dashboard's default
 * period, a figure with its own period (a twelve-month trend) keeps it; once the reader chooses
 * a period, it applies to every figure. The server applies the same rule.
 */
export function forElement(spec: Record<string, unknown> | null | undefined, filters: PageFilters, chosen: boolean): PageFilters {
  if (chosen || !spec?.period) return filters;
  const next = { ...filters };
  for (const key of TIME_KEYS) delete next[key];
  return next;
}

/** Merge a patch into the page filters. A period replaces dates, and dates replace a period. */
export function withFilters(filters: PageFilters, patch: PageFilters): PageFilters {
  const next = { ...filters };
  if ("period" in patch) {
    delete next.date_from;
    delete next.date_to;
  }
  if ("date_from" in patch || "date_to" in patch) delete next.period;
  for (const [key, value] of Object.entries(patch)) {
    if (value) next[key] = value;
    else delete next[key];
  }
  return next;
}

const iso = (d: Date) => d.toISOString().slice(0, 10);

/** A time value from a chart (a month, quarter, week or tax period) as a period on the page. */
export function timeSlice(dimension: string, value: unknown): PageFilters | null {
  const text = String(value ?? "");
  if (/^\d{4}-Q[1-4]$/.test(text)) return { period: text };
  if ((dimension === "month" || dimension === "due_month") && /^\d{4}-\d{2}/.test(text)) return { period: text.slice(0, 7) };
  if (dimension === "due_week" && /^\d{4}-\d{2}-\d{2}/.test(text)) {
    const start = new Date(text.slice(0, 10) + "T00:00:00Z");
    const end = new Date(start.getTime() + 6 * 86400000);
    return { date_from: iso(start), date_to: iso(end) };
  }
  return null;
}

/**
 * How a clicked value narrows the whole page. Entity and project charts show names, while the
 * page filters hold codes, so names are looked up in the filter options.
 */
export function pageFilterFor(key: string | null | undefined, dimension: string, value: unknown, options?: FilterOptions): PageFilters | null {
  if (!key || value === null || value === undefined || value === "") return null;
  const text = String(value);
  if (key === "period") return timeSlice(dimension, value);
  if (key === "entity") {
    const match = options?.entities.find((e) => e.label === text || e.value === text);
    return match ? { entity: match.value } : null;
  }
  if (key === "project") {
    const match = options?.projects.find((p) => p.label === text || p.value === text);
    return match ? { project: match.value } : null;
  }
  return { [key]: text };
}

/** The suggested next level first, then the rest in the server's order. */
export function drillTargets(drill: DrillInfo | null | undefined) {
  if (!drill) return { suggested: null, others: [] as DrillInfo["options"] };
  const suggested = drill.options.find((o) => o.id === drill.suggested) ?? null;
  return { suggested, others: drill.options.filter((o) => o.id !== suggested?.id) };
}

/** The chart specification drawn by another time grain (month or quarter); its title follows. */
export function regrain(spec: Record<string, unknown>, grain: string): Record<string, unknown> {
  const groupBy = Array.isArray(spec.group_by) ? (spec.group_by as string[]) : [];
  const title = typeof spec.title === "string" ? spec.title.replace(/\bby (month|quarter)\b/i, `by ${grain}`) : spec.title;
  return { ...spec, title, group_by: [grain, ...groupBy.slice(1)], sort: undefined };
}

/** 'where.customer_segment' → 'Customer segment', for chips that name a filter. */
export function filterKeyLabel(key: string) {
  const name = key.startsWith(WHERE) ? key.slice(WHERE.length) : key;
  const text = name.replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}
