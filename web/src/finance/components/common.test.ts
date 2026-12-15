import { describe, expect, it } from "vitest";
import { finished, jobErrorCode, jobErrorText, periodName, scopeParts, scopeText } from "./common";

const NAMES: Record<string, Record<string, string>> = {
  project: { TRT: "Treppan Tower" },
  entity: { FPD: "Fakhruddin Properties Development" },
  period: { year_to_date: "Year to date", "2026-Q3": "Q3 2026" },
};
const labelFor = (key: string, value: string) => NAMES[key]?.[value] ?? value;

describe("scopeParts", () => {
  it("names the page scope in a fixed order, codes as names, the period last", () => {
    const parts = scopeParts(
      { pageFilters: { period: "2026-Q3", "where.customer_segment": "Investor", project: "TRT", business: "Development" } },
      labelFor,
    );
    expect(parts.map((p) => `${p.name}: ${p.text}`)).toEqual([
      "Business: Development",
      "Project: Treppan Tower",
      "Customer segment: Investor",
      "Period: Q3 2026",
    ]);
    expect(scopeText(parts)).toBe("Development · Treppan Tower · Investor · Q3 2026");
  });

  it("shows a custom range as its dates, and leaves out the comparison", () => {
    const parts = scopeParts({ pageFilters: { date_from: "2026-10-01", date_to: "2026-10-15", compare: "previous_year" } }, labelFor);
    expect(parts).toEqual([{ key: "period", name: "Period", text: "1 Oct 2026 – 15 Oct 2026" }]);
  });

  it("reads a preset in words when the filter options do not name it", () => {
    expect(scopeText(scopeParts({ pageFilters: { period: "year_to_date" } }))).toBe("Year to date");
    expect(periodName("next_13_weeks")).toBe("Next 13 weeks");
    expect(periodName("2026-Q3", labelFor)).toBe("Q3 2026");
  });

  it("adds a figure's own filters once, and its own period over the page's", () => {
    const parts = scopeParts(
      {
        pageFilters: { project: "TRT", period: "year_to_date" },
        filters: { project: "Treppan Tower", ageing_bucket: ["61-90 days", "Over 90 days"] },
        period: "last_12_months",
      },
      labelFor,
    );
    expect(parts.map((p) => p.text)).toEqual(["Treppan Tower", "61-90 days, Over 90 days", "Last 12 months"]);
    expect(parts[1].name).toBe("Ageing bucket");
  });

  it("puts the fixed dates after the period's name, as a task keeps them", () => {
    const parts = scopeParts(
      { pageFilters: { project: "TRT", period: "year_to_date" }, dates: { date_from: "2026-01-01", date_to: "2026-11-17" } },
      labelFor,
    );
    expect(scopeText(parts)).toBe("Treppan Tower · Year to date, 1 Jan 2026 – 17 Nov 2026");
    // A frozen request has dates only.
    expect(scopeText(scopeParts({ dates: { date_from: "2026-01-01", date_to: "2026-11-17" } }))).toBe("1 Jan 2026 – 17 Nov 2026");
  });

  it("prefers a rendered figure's period label and skips empty values", () => {
    const parts = scopeParts({ pageFilters: { business: "Hospitality", entity: "", period: "2026-Q3" }, periodLabel: "Q3 2026" }, labelFor);
    expect(scopeText(parts)).toBe("Hospitality · Q3 2026");
    expect(scopeParts({})).toEqual([]);
  });
});

describe("job helpers", () => {
  it("treats a failed or cancelled job as stopped", () => {
    expect(["succeeded", "failed", "needs_clarification", "cancelled"].map(finished)).toEqual([true, true, true, true]);
    expect(["queued", "running", "retrying", undefined, null].map(finished)).toEqual([false, false, false, false, false]);
  });

  it("reads a stored job error", () => {
    const error = { code: "ungrounded_narrative", message: "The narrative contained a figure that did not come from the evidence." };
    expect(jobErrorText(error)).toBe(error.message);
    expect(jobErrorCode(error)).toBe("ungrounded_narrative");
    expect(jobErrorText(null)).toBeNull();
    expect(jobErrorText({ code: "x" })).toBeNull();
    expect(jobErrorCode(undefined)).toBe("failed");
  });
});
