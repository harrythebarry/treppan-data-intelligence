import type { Filters } from "./contracts";

/** The Source panel's trail: each step narrows the figure by one dimension value. */
export type DrillStep = { dimension: string; value: string; label?: string };

export function drillFilters(base: Filters, trail: DrillStep[]): Filters {
  return { ...base, ...Object.fromEntries(trail.map((s) => [s.dimension, s.value])) };
}

/** The next dimension on the measure's drill path that is not already fixed. */
export function nextDimension(
  drillPath: string[],
  dimensions: string[],
  fixed: Iterable<string>,
): string | null {
  const used = new Set(fixed);
  const allowed = new Set(dimensions.length ? dimensions : drillPath);
  return drillPath.find((d) => !used.has(d) && allowed.has(d)) ?? null;
}

/** Clicking a breakdown row adds (or replaces) that dimension's step. */
export function addStep(trail: DrillStep[], step: DrillStep): DrillStep[] {
  return [...trail.filter((s) => s.dimension !== step.dimension), step];
}

export function removeStep(trail: DrillStep[], index: number): DrillStep[] {
  return trail.filter((_, i) => i !== index);
}

/** The breadcrumb: step back to before the step at `index`. */
export function stepBack(trail: DrillStep[], index: number): DrillStep[] {
  return trail.slice(0, Math.max(0, index));
}
