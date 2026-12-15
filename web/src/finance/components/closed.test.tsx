import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import fixtures from "../test/fixtures.json";
import { chartSchema, controlsSchema, drillSchema, jobSchema, messageSchema, renderedDashboardSchema, revisionSchema, tileSchema } from "../lib/contracts";
import { TooltipProvider } from "./ui/tooltip";
import { ActionsProvider } from "./Actions";
import { DashboardView, FigureChart, FigureTile } from "./DashboardView";

afterEach(cleanup);

const CLOSED = { reason: "out_of_scope", label: "Outside your data access" };

const openTile = fixtures.tiles[0];
const closedTile = {
  ...openTile,
  closed: CLOSED,
  value: null,
  compare: null,
  trend: null,
  query_id: null,
  period: null,
  as_of: null,
  as_at: null,
};
const openChart = fixtures.stacked;
const closedChart = {
  ...openChart,
  closed: CLOSED,
  note: "Outside your data access.",
  drill: null,
  data: { ...openChart.data, closed: true, rows: [], row_count: 0, query_id: null, query_ids: [], executed_queries: [], request: null },
};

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

describe("a closed element is a contract of its own", () => {
  it("accepts a closed tile and chart that carry nothing, and an open one with no closed key", () => {
    expect(tileSchema.safeParse(closedTile).success).toBe(true);
    expect(chartSchema.safeParse(closedChart).success).toBe(true);
    expect(tileSchema.safeParse(openTile).success).toBe(true);
    expect(chartSchema.safeParse(openChart).success).toBe(true);
  });
  it("accepts an open tile whose figure is null: only the closed key decides", () => {
    const parsed = tileSchema.parse({ ...openTile, value: null });
    expect(parsed.closed).toBeUndefined();
  });
  it.each([["value", "123"], ["compare", { kind: "x", label: "y" }], ["trend", []], ["query_id", "q1"]])(
    "refuses a closed tile that still has %s",
    (key, v) => {
      expect(tileSchema.safeParse({ ...closedTile, [key]: v }).success).toBe(false);
    },
  );
  it("refuses a closed chart with rows, a query id or a drill, and one whose data does not say it is closed", () => {
    expect(chartSchema.safeParse({ ...closedChart, data: { ...closedChart.data, rows: openChart.data.rows } }).success).toBe(false);
    expect(chartSchema.safeParse({ ...closedChart, data: { ...closedChart.data, query_id: "q" } }).success).toBe(false);
    expect(chartSchema.safeParse({ ...closedChart, data: { ...closedChart.data, closed: undefined } }).success).toBe(false);
  });
  it("refuses an open chart whose data says it is closed, and a closed key that is null", () => {
    expect(chartSchema.safeParse({ ...openChart, data: { ...openChart.data, closed: true } }).success).toBe(false);
    expect(tileSchema.safeParse({ ...openTile, closed: null }).success).toBe(false);
  });
  it("reads rows_closed on a drill, and refuses closed rows that are not empty", () => {
    const closed = { ...fixtures.drill, rows_closed: true, row_total: 0, rows: { ...fixtures.drill.rows, closed: true, rows: [] } };
    expect(drillSchema.safeParse(closed).success).toBe(true);
    expect(drillSchema.safeParse({ ...closed, row_total: 5 }).success).toBe(false);
    expect(drillSchema.safeParse({ ...fixtures.drill, rows: { ...fixtures.drill.rows, closed: true } }).success).toBe(false);
  });
  it("reads closed controls, with the pass or fail kept and the amounts hidden", () => {
    const check = { control_id: "c1", label: "Bank", status: "pass", expected_aed: null, actual_aed: null, difference_aed: null, closed: true };
    expect(controlsSchema.safeParse({ passed: 1, total: 1, controls: [check] }).success).toBe(true);
    expect(controlsSchema.safeParse({ passed: 1, total: 1, controls: [{ ...check, actual_aed: "5" }] }).success).toBe(false);
  });
  it("reads a hidden job, message and revision, and refuses one that is hidden and still has a result", () => {
    const job = { id: "j", kind: "ask", status: "succeeded", result: null, error: null };
    expect(jobSchema.safeParse({ ...job, hidden: "out_of_scope" }).success).toBe(true);
    expect(jobSchema.safeParse({ ...job, hidden: "out_of_scope", result: { status: "ok" } }).success).toBe(false);
    const message = { id: "m", question: "q", response: null, created_at: "t", job_id: null, status: null, error: null, hidden: "out_of_scope" };
    expect(messageSchema.safeParse(message).success).toBe(true);
    const revision = { id: "r", revision: 1, question: "q", created_at: "t", spec: null };
    expect(revisionSchema.safeParse({ ...revision, hidden: "out_of_scope" }).success).toBe(true);
    expect(revisionSchema.safeParse(revision).success).toBe(false);
  });
});

describe("drawing a closed element", () => {
  it("draws a closed tile as its name and the engine's words, with no menu, source or value", () => {
    wrap(<FigureTile tile={tileSchema.parse(closedTile)} pageFilters={{}} />);
    const tile = screen.getByRole("article", { name: "Receivables outstanding" });
    expect(within(tile).getByText("Outside your data access")).toBeInTheDocument();
    expect(within(tile).queryByRole("button")).toBeNull();
    expect(tile.querySelector(".tile-value")).toBeNull();
  });
  it("draws a closed chart as its title and the engine's words, with no canvas, hint or actions", () => {
    const { container } = wrap(<FigureChart chart={chartSchema.parse(closedChart)} pageFilters={{}} drillable />);
    const chart = screen.getByRole("region", { name: openChart.title });
    expect(within(chart).getByText("Outside your data access")).toBeInTheDocument();
    expect(container.querySelector(".chart-canvas")).toBeNull();
    expect(within(chart).queryByRole("button")).toBeNull();
    expect(container.querySelector(".chart-hint")).toBeNull();
  });
  it("says it once, not twelve times, when every element of a view is closed", () => {
    const dashboard = renderedDashboardSchema.parse({
      title: "Receivables",
      sections: [{ title: "Position", tiles: [closedTile, closedTile], charts: [closedChart] }],
    });
    wrap(<DashboardView dashboard={dashboard} pageFilters={{}} />);
    expect(screen.getByText("Nothing on this view is open to your role")).toBeInTheDocument();
    expect(screen.queryByText("Outside your data access")).toBeNull();
  });
  it("draws the open ones and the locked ones side by side when only some are closed", () => {
    const dashboard = renderedDashboardSchema.parse({
      title: "Receivables",
      sections: [{ title: "Position", tiles: [openTile, { ...closedTile, id: "OTHER", label: "Other figure" }], charts: [] }],
    });
    wrap(<DashboardView dashboard={dashboard} pageFilters={{}} />);
    expect(screen.getByText("54.2M")).toBeInTheDocument();
    expect(within(screen.getByRole("article", { name: "Other figure" })).getByText("Outside your data access")).toBeInTheDocument();
  });
});
