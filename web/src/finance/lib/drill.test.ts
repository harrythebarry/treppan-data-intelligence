import { describe, expect, it } from "vitest";
import { addStep, drillFilters, nextDimension, removeStep, stepBack, type DrillStep } from "./drill";

const path = ["business", "project", "customer"];
const dims = ["unit", "month", "entity", "project", "business", "customer", "ageing_bucket"];

describe("the Source panel drill trail", () => {
  it("starts with the first dimension of the drill path", () => {
    expect(nextDimension(path, dims, [])).toBe("business");
  });
  it("skips dimensions already fixed by the figure's filters", () => {
    expect(nextDimension(path, dims, ["business"])).toBe("project");
    expect(nextDimension(path, dims, ["business", "project", "customer"])).toBeNull();
  });
  it("steps down layer by layer", () => {
    let trail: DrillStep[] = [];
    trail = addStep(trail, { dimension: "business", value: "Development" });
    expect(nextDimension(path, dims, Object.keys(drillFilters({}, trail)))).toBe("project");
    trail = addStep(trail, { dimension: "project", value: "Lake Central" });
    expect(drillFilters({ ageing_bucket: "Over 90 days" }, trail)).toEqual({
      ageing_bucket: "Over 90 days",
      business: "Development",
      project: "Lake Central",
    });
    expect(nextDimension(path, dims, Object.keys(drillFilters({}, trail)))).toBe("customer");
  });
  it("replaces a step on the same dimension", () => {
    const trail = addStep([{ dimension: "business", value: "Trading" }], { dimension: "business", value: "Development" });
    expect(trail).toEqual([{ dimension: "business", value: "Development" }]);
  });
  it("steps back to a crumb or removes any chip", () => {
    const trail: DrillStep[] = [
      { dimension: "business", value: "Development" },
      { dimension: "project", value: "Lake Central" },
      { dimension: "customer", value: "Customer LKC-0001" },
    ];
    expect(stepBack(trail, 1)).toEqual(trail.slice(0, 1));
    expect(stepBack(trail, 0)).toEqual([]);
    expect(removeStep(trail, 1)).toEqual([trail[0], trail[2]]);
  });
});
