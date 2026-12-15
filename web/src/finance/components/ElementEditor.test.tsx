import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { stubFetch } from "../test/fetch";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ElementEditor } from "./ElementEditor";

beforeEach(() => {
  stubFetch();
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function editor(spec: Record<string, unknown>, kind: "tile" | "chart" = "tile") {
  const saved: unknown[] = [];
  let failNext: Error | null = null;
  const onSave = async (spec: unknown) => {
    saved.push(spec);
    if (failNext) {
      const error = failNext;
      failNext = null;
      throw error;
    }
  };
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <ElementEditor target={{ ref: { section: 0, kind, index: 0, count: 1 }, spec, name: "Receivables outstanding" }} onClose={() => {}} onSave={onSave} />
    </QueryClientProvider>,
  );
  return { saved, failNext: (error: Error) => void (failNext = error) };
}

describe("editing one tile", () => {
  it("keeps filters the form does not show, and drops a scope set back to All", async () => {
    const { saved } = editor({
      measure: "AR_OPEN",
      period: "this_quarter",
      filters: { business: ["Development"], customer_segment: ["Investor"] },
    });
    expect(screen.getByText(/customer segment: Investor/)).toBeInTheDocument();
    fireEvent.change(screen.getByRole("textbox", { name: /^Label/ }), { target: { value: "Open receivables" } });
    fireEvent.change(screen.getByRole("combobox", { name: /^Business/ }), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(saved).toHaveLength(1));
    expect(saved[0]).toEqual({
      measure: "AR_OPEN",
      label: "Open receivables",
      period: "this_quarter",
      filters: { customer_segment: ["Investor"] },
    });
  });

  it("keeps a filter of several values unless another is chosen, and shows the server's refusal", async () => {
    const { saved, failNext } = editor({ id: "by_project", kind: "bar", measures: ["AR_OPEN"], group_by: ["project"], filters: { business: ["Development", "Trading"] } }, "chart");
    expect(screen.getByRole("option", { name: "Several: Development, Trading" })).toBeInTheDocument();
    failNext(new Error("This chart cannot be drawn: A line needs a time dimension such as month."));
    fireEvent.change(screen.getByRole("combobox", { name: /^Chart type/ }), { target: { value: "line" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await screen.findByText(/A line needs a time dimension/);
    expect(saved[0]).toMatchObject({ kind: "line", filters: { business: ["Development", "Trading"] }, group_by: ["project"] });
  });
});
