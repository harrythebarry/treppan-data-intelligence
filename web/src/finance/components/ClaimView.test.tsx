import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { stubFetch } from "../test/fetch";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { resultSchema } from "../lib/contracts";
import { claimFigure } from "../lib/claims";
import { TooltipProvider } from "./ui/tooltip";
import { ActionsProvider } from "./Actions";
import { Results } from "./Results";

const plan = { claim: "Collections fell in October because of Treppan Tower", testable: true, assertions: [] };
const claim = {
  statement: plan.claim,
  verdict: "partly_supported",
  verdict_label: "Partly supported",
  testable: true,
  as_of: "2026-11-17",
  counts: { supported: 1, partly_supported: 1 },
  caveats: ["Attribution shows where a change sits in the ledger."],
  assertions: [
    {
      id: "A1",
      text: "Collections against plan fell in October",
      kind: "change",
      verdict: "supported",
      verdict_label: "Supported",
      finding: "Collections against plan fell: -6.6 percentage points against Sep 2026.",
      strength: "strong",
      figures: [{ label: "Change", value: -6.6, unit: "pp", role: "change" }],
    },
    {
      id: "A2",
      text: "Treppan Tower drove the fall",
      kind: "cause",
      verdict: "partly_supported",
      verdict_label: "Partly supported",
      finding: "Treppan Tower accounts for 36.4% of the change.",
      strength: "moderate",
      drivers: [
        {
          dimension: "project",
          dimension_label: "Project",
          method: "ratio",
          unit: "pp",
          total_change: -6.6,
          compared_with: "Sep 2026",
          rows: [
            { member: "Treppan Tower", contribution: -2.4, share: 0.364, claimed: true },
            { member: "Hatimi Residences", contribution: -2.2, share: 0.333 },
          ],
        },
      ],
    },
  ],
};

let calls: { url: string; init?: RequestInit }[] = [];
beforeEach(() => {
  calls = stubFetch((url) =>
    url.includes("/claims/recheck")
      ? new Response(
          JSON.stringify({
            loads: ["2026-10-31", "2026-11-17"].map((as_of, i) => ({
              publication_id: "p" + i,
              as_of,
              verdict: i ? "supported" : "contradicted",
              verdict_label: i ? "Supported" : "Contradicted",
              assertions: [],
            })),
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        )
      : new Response("{}", { status: 404 }),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function show() {
  const result = resultSchema.parse({
    status: "succeeded",
    type: "claim",
    route: "composed",
    route_label: "Claim checked against the ledger",
    narrative: { headline: "Partly supported", paragraphs: ["The fall is real."] },
    claim,
    claim_plan: plan,
  });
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

describe("a checked claim", () => {
  it("leads with the server's verdict and shows each part with its drivers", () => {
    const { container } = show();
    const banner = screen.getByRole("region", { name: "Verdict on the claim" });
    expect(within(banner).getByText("Partly supported")).toBeTruthy();
    expect(within(banner).getByText(/2 parts tested: 1 supported · 1 partly supported/)).toBeTruthy();
    expect(container.querySelectorAll(".assertion-card")).toHaveLength(2);
    const claimed = container.querySelector(".driver-row.claimed");
    expect(claimed?.textContent).toContain("Treppan Tower");
    expect(claimed?.textContent).toContain("-2.4 pp");
    expect(claimed?.textContent).toContain("36.4% of change");
  });

  it("tests the same plan on every load", async () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: /Test on every load/ }));
    expect(await screen.findByText(/The verdict changed between loads/)).toBeTruthy();
    const { init } = calls.find((c) => c.url.includes("/claims/recheck"))!;
    expect(JSON.parse(String(init?.body)).plan).toEqual(plan);
  });
});

describe("claim figures", () => {
  it("reads in their units", () => {
    expect(claimFigure(-6.6, "pp", true)).toBe("-6.6 pp");
    expect(claimFigure(1.25, "pp", true)).toBe("+1.3 pp");
    expect(claimFigure(91.7, "%")).toBe("91.7%");
    expect(claimFigure(-2399695, "AED")).toBe("-AED 2.4M");
    expect(claimFigure(7, "months")).toBe("7 months");
  });
});
