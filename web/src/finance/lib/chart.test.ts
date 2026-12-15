import { describe, expect, it } from "vitest";
import fixtures from "../test/fixtures.json";
import { chartSchema } from "./contracts";
import { comboParts, ordinalOrder, pivot, pointTarget, waterfall, worstSignoff } from "./chart";

const stacked = chartSchema.parse(fixtures.stacked);
const bridge = chartSchema.parse(fixtures.waterfall);
const combo = chartSchema.parse(fixtures.combo);

describe("stacked bars", () => {
  it("pivots long rows by series, keeping the categories in backend order", () => {
    const p = pivot(stacked);
    expect(p.categories[0]).toBeNull();
    expect(p.labels[0]).toBe("No project");
    expect(p.labels).toContain("Lake Central");
    expect(p.series.map((s) => s.label)).toEqual(["Not due", "1-30 days", "31-60 days", "61-90 days", "Over 90 days"]);
    expect(p.ordinal).toBe(true);
    const over90 = p.series.find((s) => s.key === "Over 90 days")!;
    expect(over90.values[p.labels.indexOf("Lake Central")]).toBe(6854532.52);
  });
  it("orders range buckets naturally and leaves other series alone", () => {
    expect(ordinalOrder(["Over 90 days", "Not due", "1-30 days", "61-90 days"]).order).toEqual([
      "Not due",
      "1-30 days",
      "61-90 days",
      "Over 90 days",
    ]);
    expect(ordinalOrder(["Customer collections", "Payroll"])).toEqual({
      order: ["Customer collections", "Payroll"],
      ordinal: false,
    });
  });
  it("makes one segment per measure when there is no series column", () => {
    const wide = chartSchema.parse({ ...fixtures.stacked, series: null, y: ["ar_open"] });
    expect(pivot(wide).series).toHaveLength(1);
  });
});

describe("waterfall", () => {
  it("stands openings and closings on zero and floats movements from the running total", () => {
    const steps = waterfall(bridge);
    expect(steps[0]).toMatchObject({ role: "opening", offset: 0, size: 348249330.33 });
    const collections = steps[1];
    expect(collections).toMatchObject({ role: "movement", value: 432565134.54, offset: 348249330.33 });
    const charges = steps.find((s) => s.label === "Bank charges")!;
    expect(charges.value).toBeLessThan(0);
    expect(charges.offset).toBeCloseTo(charges.end, 2);
    expect(charges.size).toBeCloseTo(149264.63, 2);
    expect(steps.at(-1)).toMatchObject({ role: "closing", offset: 0, size: 469293313.13 });
  });
});

describe("waterfall under a project scope", () => {
  it("draws movements only, stepping from zero", () => {
    const rows = bridge.data.rows.filter((r) => r.bridge_role === "movement").slice(0, 3);
    const steps = waterfall({ ...bridge, data: { ...bridge.data, rows } });
    expect(steps.map((s) => s.role)).toEqual(["movement", "movement", "movement"]);
    expect(steps[0]).toMatchObject({ start: 0, offset: 0 });
    expect(steps[1].start).toBeCloseTo(steps[0].end, 2);
  });
  it("stacks a step below zero downwards, and splits one that crosses zero", () => {
    const rows = [
      { cash_flow_category: "Receipts", net_cash_movement: "10", bridge_role: "movement" },
      { cash_flow_category: "Payments", net_cash_movement: "-25", bridge_role: "movement" },
      { cash_flow_category: "Charges", net_cash_movement: "-5", bridge_role: "movement" },
    ];
    const [a, b, c] = waterfall({ ...bridge, data: { ...bridge.data, rows } });
    expect(a).toMatchObject({ offset: 0, size: 10, below: null });
    expect(b).toMatchObject({ start: 10, end: -15, offset: 0, size: 10, below: -15 });
    expect(c).toMatchObject({ start: -15, end: -20, offset: -15, size: -5, below: null });
  });
});

describe("combo", () => {
  it("puts line columns on the second axis and the rest as bars", () => {
    expect(comboParts(combo)).toEqual({
      bars: ["collections_plan", "collections_actual"],
      lines: ["collections_vs_plan"],
    });
  });
});

describe("a clicked point", () => {
  it("adds the clicked category and series to the chart's filters", () => {
    expect(pointTarget(stacked, "Lake Central", "Over 90 days")).toEqual({
      measure: "AR_OPEN",
      filters: { project: "Lake Central", ageing_bucket: "Over 90 days" },
      period: null,
    });
  });
  it("uses the clicked series' measure on a chart of several measures", () => {
    expect(pointTarget(combo, "2026-01-01", "collections_actual")).toEqual({
      measure: "COLLECTIONS_ACTUAL",
      filters: { month: "2026-01-01" },
      period: "last_12_months",
    });
  });
  it("names the least settled sign-off of a chart", () => {
    expect(worstSignoff([{ state: "reconciled" }, { state: "under_review" }, null])?.state).toBe("under_review");
  });
});
