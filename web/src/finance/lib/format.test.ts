import { describe, expect, it } from "vitest";
import {
  compareText,
  formatAxis,
  formatCell,
  formatDate,
  formatDelta,
  formatMoneyFull,
  formatMoneyShort,
  formatMonth,
  formatNumber,
  formatPercent,
  formatWeek,
  formatWithUnit,
  tileFigure,
} from "./format";

describe("number grouping", () => {
  it("groups in thousands (international grouping)", () => {
    expect(formatNumber("1234567")).toBe("1,234,567");
    expect(formatNumber("685903.000")).toBe("685,903");
    expect(formatNumber(-1234567.5)).toBe("-1,234,567.5");
  });
  it("shows null as a dash", () => {
    expect(formatNumber(null)).toBe("–");
    expect(formatCell(null, "ar_open", { format: "money" })).toBe("–");
  });
});

describe("money", () => {
  it("abbreviates on tiles", () => {
    expect(formatMoneyShort("469293313.13")).toBe("AED 469.3M");
    expect(formatMoneyShort("-2400000")).toBe("-AED 2.4M");
    expect(formatMoneyShort("1366254960.00")).toBe("AED 1.4B");
    expect(formatMoneyShort("475536.23")).toBe("AED 475.5K");
    expect(formatMoneyShort("950")).toBe("AED 950");
  });
  it("is in full in tables, with two decimals", () => {
    expect(formatMoneyFull("1234567")).toBe("1,234,567.00");
    expect(formatMoneyFull("-12400")).toBe("-12,400.00");
    expect(formatCell("884952.18", "ar_overdue", { format: "money", unit: "AED" })).toBe("884,952.18");
  });
  it("splits the unit from the figure on a tile", () => {
    expect(tileFigure("469293313.13", "money", "AED")).toEqual({ prefix: "AED", text: "469.3M" });
    expect(tileFigure("-7654311.58", "money", "AED")).toEqual({ prefix: "-AED", text: "7.7M" });
    expect(tileFigure("34.7", "number", "days")).toEqual({ text: "34.7", suffix: "days" });
    expect(tileFigure("96.5", "percent", "%")).toEqual({ text: "96.5%" });
    expect(tileFigure(null, "money", "AED")).toEqual({ text: "–" });
  });
  it("abbreviates money axes without trailing zeros", () => {
    expect(formatAxis(20000000, "money", "AED")).toBe("AED 20M");
    expect(formatAxis(-10000000, "money", "AED")).toBe("-AED 10M");
    expect(formatAxis(45, "percent", "%")).toBe("45%");
  });
});

describe("percent and units", () => {
  it("formats percent and days", () => {
    expect(formatPercent("91.66")).toBe("91.7%");
    expect(formatWithUnit("37.8", "number", "days")).toBe("37.8 days");
    expect(formatWithUnit("30260990.92", "money", "AED")).toBe("AED 30,260,990.92");
  });
  it("shows the change on a tile", () => {
    expect(formatDelta(-5.7)).toBe("−5.7%");
    expect(formatDelta(13.2)).toBe("+13.2%");
    expect(compareText({ delta: 0.6, delta_pct: null }, "percent", "%")).toEqual({ text: "+0.6 pts", sign: 1 });
    expect(compareText({ delta: -12400, delta_pct: null }, "money", "AED")).toEqual({ text: "−AED 12.4K", sign: -1 });
  });
});

describe("dates", () => {
  it("reads calendar dates without shifting them", () => {
    expect(formatDate("2026-11-17")).toBe("17 Nov 2026");
    expect(formatMonth("2026-11-01")).toBe("Nov 2026");
    expect(formatWeek("2026-11-16")).toBe("w/c 16 Nov");
  });
  it("shows timestamps in Dubai time", () => {
    expect(formatDate("2026-11-18T13:16:09+05:30", true)).toBe("18 Nov 2026, 11:46");
  });
  it("picks the grain from the column", () => {
    expect(formatCell("2026-01-01", "month", { format: "date", dimension: "month" })).toBe("Jan 2026");
    expect(formatCell("2026-11-30", "due_week", { format: "date", dimension: "due_week" })).toBe("w/c 30 Nov");
    expect(formatCell("2025-09-30", "due_date", { format: "date" })).toBe("30 Sep 2025");
  });
});
