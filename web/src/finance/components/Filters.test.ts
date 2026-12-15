import { describe, expect, it } from "vitest";
import { filterOptionsSchema } from "../lib/contracts";
import { readFilters } from "../lib/workspace";
import { entityOptions, narrowFilters, projectOptions } from "./Filters";

const options = filterOptionsSchema.parse({
  businesses: ["Development", "Hospitality"],
  entities: [
    { value: "FPD", label: "Fakhruddin Properties Development", business: "Development" },
    { value: "FPUK", label: "Fakhruddin Properties UK", business: "Development" },
    { value: "FHO", label: "Fakhruddin Hospitality", business: "Hospitality" },
  ],
  projects: [
    { value: "TRT", label: "Treppan Tower", business: "Development", entity: "FPD", status: "Under construction" },
    { value: "LDN", label: "London Residences", business: "Development", entity: "FPUK", status: "Completed" },
  ],
  periods: [{ value: "year_to_date", label: "Year to date" }],
  loads: [],
});

describe("page filters", () => {
  it("reads only the finance filter keys from the URL", () => {
    expect(readFilters(new URLSearchParams("business=Development&unknown=x&period=this_quarter&view=y"))).toEqual({
      business: "Development",
      period: "this_quarter",
    });
  });
  it("narrows entities and projects by business", () => {
    expect(entityOptions(options, "Development").map((e) => e.value)).toEqual(["FPD", "FPUK"]);
    expect(projectOptions(options, "Development", "FPUK").map((p) => p.value)).toEqual(["LDN"]);
    expect(projectOptions(options, "Hospitality")).toEqual([]);
  });
  it("drops an entity or project that does not belong to the business chosen", () => {
    expect(narrowFilters({ business: "Hospitality", entity: "FPD", project: "TRT" }, options)).toEqual({
      business: "Hospitality",
    });
    expect(narrowFilters({ business: "Development", entity: "FPUK", project: "TRT" }, options)).toEqual({
      business: "Development",
      entity: "FPUK",
    });
  });
  it("lets a custom range replace the preset period", () => {
    expect(narrowFilters({ period: "year_to_date", date_from: "2026-01-01", date_to: "2026-03-31" }, options)).toEqual({
      date_from: "2026-01-01",
      date_to: "2026-03-31",
    });
  });
});
