import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { stubFetch } from "../test/fetch";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import fixtures from "../test/fixtures.json";
import { TooltipProvider } from "./ui/tooltip";
import { WorkspaceProvider } from "../lib/workspace";
import { SourcePanel } from "./SourcePanel";

let bodies: { filters: Record<string, string>; breakdown: string | null }[] = [];

beforeEach(() => {
  bodies = [];
  stubFetch((url, init) => {
    if (url.endsWith("/drill")) {
      const body = JSON.parse(String(init?.body));
      bodies.push(body);
      return new Response(JSON.stringify({ ...fixtures.drill, filters: body.filters, breakdown_dimension: body.breakdown }), { status: 200 });
    }
    return new Response("{}", { status: 404 });
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("the Source panel", () => {
  it("drills layer by layer along the measure's path and can step back", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <TooltipProvider>
            <WorkspaceProvider>
              <SourcePanel
                target={{ measure: "AR_OVERDUE", label: "Receivables overdue", drillPath: ["business", "project", "customer"] }}
                onClose={() => undefined}
              />
            </WorkspaceProvider>
          </TooltipProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await screen.findByText("AED 30,260,990.92");
    expect(bodies[0]).toMatchObject({ filters: {}, breakdown: "business" });
    expect(screen.getByText(/1–3 of 341/)).toBeInTheDocument();
    fireEvent.click(await screen.findByRole("button", { name: /Development/ }));
    await waitFor(() => expect(bodies.at(-1)).toMatchObject({ filters: { business: "Development" }, breakdown: "project" }));
    const crumb = await screen.findByRole("button", { name: "Business Development" });
    expect(crumb).toHaveClass("current");
    fireEvent.click(screen.getByRole("button", { name: "Remove Business Development" }));
    // Back at the top: the first request is served again from the cache.
    await waitFor(() => expect(screen.getByRole("button", { name: "All" })).toHaveClass("current"));
    expect(screen.queryByRole("button", { name: "Business Development" })).toBeNull();
    expect(screen.getByRole("combobox", { name: "Break down by" })).toHaveValue("business");
  });
});
