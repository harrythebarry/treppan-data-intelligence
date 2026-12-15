import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { stubFetch } from "../test/fetch";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import fixtures from "../test/fixtures.json";
import { resultSchema } from "../lib/contracts";
import { TooltipProvider } from "./ui/tooltip";
import { ActionsProvider } from "./Actions";
import { Results } from "./Results";

beforeEach(() => {
  stubFetch();
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const dso = fixtures.tiles[4];
const dsoRow = {
  columns: ["dso"],
  rows: [{ dso: "34.7" }],
  column_metadata: { dso: { label: "Days sales outstanding", unit: "days", numeric: true } },
  query_id: "query-dso",
};

function answer(datasets: object[]) {
  const result = resultSchema.parse({ status: "succeeded", route: "certified", cards: [dso], datasets });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <TooltipProvider>
          <ActionsProvider>
            <Results result={result} conversational suggestions={false} />
          </ActionsProvider>
        </TooltipProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("an answer with a headline figure", () => {
  it("shows the figure once, as its tile, not again from the query's single row", () => {
    const { container } = answer([{ ...dsoRow, request: { measures: ["DSO"], group_by: [] } }]);
    expect(screen.getByRole("article", { name: "Days sales outstanding" })).toBeInTheDocument();
    expect(container.querySelector(".answer-metric")).toBeNull();
  });
  it("still shows rows the tiles do not cover", () => {
    const { container } = answer([
      { ...dsoRow, query_id: "query-sql", request: null },
      { ...dsoRow, query_id: "query-ar", request: { measures: ["DSO", "AR_OPEN"], group_by: [] } },
    ]);
    expect(container.querySelectorAll(".answer-metric")).toHaveLength(2);
  });
});
