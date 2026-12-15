import { describe, expect, it } from "vitest";
import { dashboardControlsSchema, drillInfoSchema, filterOptionsSchema } from "./contracts";
import { elideShared } from "./chart";
import { drillTargets, filterKeyLabel, forElement, pageFilterFor, regrain, timeSlice, withFilters } from "./slicing";
import { readFilters } from "./workspace";
import { extraFilters, periodGroups, scopeShown } from "../components/Filters";

const options = filterOptionsSchema.parse({
  businesses: ["Development"],
  entities: [{ value: "FPD", label: "Fakhruddin Properties Development", business: "Development" }],
  projects: [{ value: "TRT", label: "Treppan Tower", business: "Development", entity: "FPD" }],
  periods: [
    { value: "year_to_date", label: "Year to date", group: "Relative to the load" },
    { value: "2026", label: "2026 to date", group: "Years" },
    { value: "2026-Q4", label: "Q4 2026 to date", group: "Quarters" },
    { value: "2026-10", label: "October 2026", group: "Months" },
  ],
  loads: [],
});

describe("time slicing", () => {
  it("lets a figure keep its own period until the reader chooses one", () => {
    const page = { period: "year_to_date", business: "Development" };
    const trend = { period: "last_12_months", measures: ["CASH_RECEIPTS"] };
    expect(forElement(trend, page, false)).toEqual({ business: "Development" });
    expect(forElement(trend, page, true)).toEqual(page);
    expect(forElement({ measures: ["CASH_RECEIPTS"] }, page, false)).toEqual(page);
  });
  it("turns a clicked month, quarter or week into a period for the page", () => {
    expect(timeSlice("month", "2026-10-01")).toEqual({ period: "2026-10" });
    expect(timeSlice("quarter", "2026-Q3")).toEqual({ period: "2026-Q3" });
    expect(timeSlice("tax_period", "2026-Q2")).toEqual({ period: "2026-Q2" });
    expect(timeSlice("due_week", "2026-11-23")).toEqual({ date_from: "2026-11-23", date_to: "2026-11-29" });
    expect(timeSlice("month", "October")).toBeNull();
  });
  it("replaces dates with a period and a period with dates", () => {
    expect(withFilters({ date_from: "2026-01-01", business: "Development" }, { period: "2026-Q3" })).toEqual({
      business: "Development",
      period: "2026-Q3",
    });
    expect(withFilters({ period: "2026" }, { date_from: "2026-11-23", date_to: "2026-11-29" })).toEqual({
      date_from: "2026-11-23",
      date_to: "2026-11-29",
    });
  });
  it("groups the periods as the server lists them", () => {
    expect(periodGroups(options.periods).map((g) => [g.label, g.options.length])).toEqual([
      ["Relative to the load", 1],
      ["Years", 1],
      ["Quarters", 1],
      ["Months", 1],
    ]);
  });
  it("draws a chart by another grain and renames it to match", () => {
    expect(regrain({ title: "Receipts and payments by month", group_by: ["month"], sort: "dimension" }, "quarter")).toEqual({
      title: "Receipts and payments by quarter",
      group_by: ["quarter"],
      sort: undefined,
    });
  });
});

describe("filters a dashboard offers", () => {
  const controls = dashboardControlsSchema.parse({
    filters: [
      { id: "business", key: "business", label: "Business", scope: true, applies_to: 4, of: 4 },
      { id: "customer_segment", key: "where.customer_segment", label: "Customer segment", applies_to: 2, of: 4 },
    ],
    time: { period: true, compare: true },
  });
  it("shows only the scope filters the dashboard lists", () => {
    expect(scopeShown(controls, "business")).toBe(true);
    expect(scopeShown(controls, "project")).toBe(false);
    expect(scopeShown(undefined, "project")).toBe(true);
  });
  it("keeps dimension filters and the comparison in the URL", () => {
    expect(readFilters(new URLSearchParams("where.customer_segment=Investor&compare=previous_year&view=x"))).toEqual({
      "where.customer_segment": "Investor",
      compare: "previous_year",
    });
  });
  it("lists dimension filters set by a drill that the dashboard does not offer", () => {
    const page = { "where.customer_segment": "Investor", "where.customer": "A. Buyer", business: "Development" };
    expect(extraFilters(page, controls.filters)).toEqual([["where.customer", "A. Buyer"]]);
    expect(filterKeyLabel("where.customer_segment")).toBe("Customer segment");
  });
});

describe("drill-down", () => {
  const drill = drillInfoSchema.parse({
    dimension: "business",
    label: "Business",
    filter: "business",
    suggested: "entity",
    options: [
      { id: "project", label: "Project" },
      { id: "entity", label: "Legal entity" },
    ],
  });
  it("offers the suggested level first", () => {
    const { suggested, others } = drillTargets(drill);
    expect(suggested?.id).toBe("entity");
    expect(others.map((o) => o.id)).toEqual(["project"]);
  });
  it("maps a clicked name to the page filter's code", () => {
    expect(pageFilterFor("business", "business", "Development", options)).toEqual({ business: "Development" });
    expect(pageFilterFor("entity", "entity", "Fakhruddin Properties Development", options)).toEqual({ entity: "FPD" });
    expect(pageFilterFor("project", "project", "Treppan Tower", options)).toEqual({ project: "TRT" });
    expect(pageFilterFor("project", "project", "No such project", options)).toBeNull();
    expect(pageFilterFor("where.ageing_bucket", "ageing_bucket", "Over 90 days", options)).toEqual({
      "where.ageing_bucket": "Over 90 days",
    });
    expect(pageFilterFor("period", "month", "2026-10-01", options)).toEqual({ period: "2026-10" });
  });
  it("drops the words every axis label shares, so names stay apart", () => {
    expect(elideShared(["Fakhruddin Properties Development", "Fakhruddin Properties UK"])).toEqual(["… Development", "… UK"]);
    expect(elideShared(["Development", "Hospitality"])).toEqual(["Development", "Hospitality"]);
    expect(elideShared(["Treppan Tower"])).toEqual(["Treppan Tower"]);
  });
});
