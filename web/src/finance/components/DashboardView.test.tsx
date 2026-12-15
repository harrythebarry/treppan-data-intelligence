import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { stubFetch } from "../test/fetch";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import fixtures from "../test/fixtures.json";
import { tileSchema } from "../lib/contracts";
import { TooltipProvider } from "./ui/tooltip";
import { ActionsProvider } from "./Actions";
import { balanceDate, bentoSpans, chartSpans, FigureTile, tileColumns } from "./DashboardView";
import { chartSchema } from "../lib/contracts";

beforeEach(() => {
  stubFetch();
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function wrap(children: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <TooltipProvider>
          <ActionsProvider>{children}</ActionsProvider>
        </TooltipProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const [open, overdue, , plan, dso] = fixtures.tiles.map((t) => tileSchema.parse(t));

describe("a tile", () => {
  it("shows the abbreviated figure with its unit and the comparison", () => {
    wrap(<FigureTile tile={open} pageFilters={{}} />);
    const tile = screen.getByRole("article", { name: "Receivables outstanding" });
    expect(within(tile).getByText("54.2M")).toBeInTheDocument();
    expect(within(tile).getByText("AED")).toBeInTheDocument();
    expect(within(tile).getByText("−5.7%").closest(".delta-badge")).toHaveClass("good");
    expect(within(tile).getByText("vs load of 10 Nov")).toBeInTheDocument();
  });
  it("shows the sign-off state, under review in its own words", () => {
    wrap(<FigureTile tile={overdue} pageFilters={{}} />);
    expect(screen.getByRole("button", { name: /Sign-off: Under review/ })).toHaveClass("signoff-under_review");
  });
  it("shows a percentage change in points when there is no percentage", () => {
    wrap(<FigureTile tile={plan} pageFilters={{}} />);
    expect(screen.getByText("96.5%")).toBeInTheDocument();
    expect(screen.getByText("+0.6 pts")).toBeInTheDocument();
  });
  it("shows a ratio with its unit", () => {
    wrap(<FigureTile tile={dso} pageFilters={{}} />);
    expect(screen.getByText("34.7")).toBeInTheDocument();
    expect(screen.getByText("days")).toBeInTheDocument();
  });
  it("says so when there are no rows, and outlines a fired alert", () => {
    wrap(<FigureTile tile={{ ...open, value: null, compare: null }} pageFilters={{}} options={{ alert: "Above the threshold." }} />);
    expect(screen.getByText("No figure for this selection")).toBeInTheDocument();
    expect(screen.getByRole("article")).toHaveClass("fired");
    expect(screen.getByRole("alert")).toHaveTextContent("Above the threshold.");
  });
  it("offers Source and Explain in its menu, and no Pin, task or room (those are the modules'), and opens Source from the figure itself", () => {
    wrap(<FigureTile tile={open} pageFilters={{}} />);
    expect(screen.getByRole("button", { name: /^Receivables outstanding: AED 54\.2M\s*\.\s*Open source$/ })).toBeInTheDocument();
    fireEvent.keyDown(screen.getByRole("button", { name: "Actions for Receivables outstanding" }), { key: "Enter" });
    for (const name of ["Source", "Explain"]) expect(screen.getByRole("menuitem", { name })).toBeInTheDocument();
    for (const name of ["Pin", "Raise task", "Open room"]) expect(screen.queryByRole("menuitem", { name })).toBeNull();
  });
  it("draws the twelve months behind it, the unfinished month dashed", () => {
    const months = Array.from({ length: 12 }, (_, i) => ({ month: `2026-${String(i + 1).padStart(2, "0")}-01`, value: String(100 + i), complete: i < 11 }));
    const { container } = wrap(<FigureTile tile={{ ...open, trend: months }} pageFilters={{}} />);
    const spark = container.querySelector("svg.sparkline");
    expect(spark).toHaveAttribute("aria-label", "Receivables outstanding, the last 12 months");
    expect(spark?.querySelector("path[stroke-dasharray]")).not.toBeNull();
  });
});

describe("the chart grid", () => {
  it("pairs charts and widens a wide chart or one left alone", () => {
    const c = chartSchema.parse(fixtures.combo);
    const w = chartSchema.parse(fixtures.waterfall);
    expect(chartSpans([w, c, c])).toEqual([true, false, false]);
    expect(chartSpans([c, w, c])).toEqual([true, true, true]);
    expect(chartSpans([c, c, c])).toEqual([false, false, true]);
  });
  it("lays charts out as a bento: pairs split evenly, or 8/4 beside a part-to-whole chart", () => {
    const c = chartSchema.parse(fixtures.combo);
    const w = chartSchema.parse(fixtures.waterfall);
    const donut = { ...c, kind: "donut" };
    expect(bentoSpans([w, c, c])).toEqual([12, 6, 6]);
    expect(bentoSpans([c, donut])).toEqual([8, 4]);
    expect(bentoSpans([donut, c, c])).toEqual([4, 8, 12]);
  });
  it("balances the stat cards in rows", () => {
    expect([1, 4, 5, 6, 7, 8].map(tileColumns)).toEqual([1, 4, 5, 3, 4, 4]);
  });
});

describe("the date a balance is as of", () => {
  const period = (date_to: string) => ({ preset: null, label: null, date_from: null, date_to });
  it("names the month end a balance was read at", () => {
    expect(balanceDate({ kind: "balance", as_of: "2026-09-30", as_at: "2026-09-30", period: period("2026-09-30") })).toEqual({
      text: "At 30 Sep 2026",
      held: false,
    });
  });
  it("says when a balance stays at the load date although the period ends earlier", () => {
    expect(balanceDate({ kind: "balance", as_of: "2026-11-17", as_at: null, period: period("2026-09-30") })).toEqual({
      text: "As of 17 Nov 2026, the load date",
      held: true,
    });
  });
  it("says nothing for a flow, or a balance on the period's last day", () => {
    expect(balanceDate({ kind: "flow", as_of: "2026-11-17", as_at: null, period: period("2026-09-30") })).toBeNull();
    expect(balanceDate({ kind: "balance", as_of: "2026-11-17", as_at: null, period: period("2026-11-17") })).toBeNull();
  });
});
