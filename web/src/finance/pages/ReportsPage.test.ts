import { describe, expect, it } from "vitest";
import { previewState } from "./ReportsPage";

describe("previewState", () => {
  it("says the report is being prepared only while a job runs", () => {
    expect(previewState({ creating: false, active: true, lastTurn: { status: "failed" } }).title).toBe(
      "The report is being prepared",
    );
  });

  it("gives the reason the last instruction failed, not how to start", () => {
    const state = previewState({
      creating: false,
      active: false,
      lastTurn: { status: "failed", error: { code: "ungrounded_narrative", message: "The narrative contained a figure that did not come from the evidence." } },
    });
    expect(state.title).toBe("The report could not be prepared");
    expect(state.text).toBe("The narrative contained a figure that did not come from the evidence. Retry the instruction, or describe the report again.");
    expect(previewState({ creating: false, active: false, lastTurn: { status: "failed", error: null } }).text).toMatch(/^The report could not be prepared\./);
  });

  it("points to a question waiting for a reply", () => {
    expect(
      previewState({ creating: false, active: false, lastTurn: { status: "needs_clarification", result: { clarification: "Which month?" } } }).title,
    ).toBe("The report needs a little more detail");
  });

  it("offers templates only when starting a report", () => {
    expect(previewState({ creating: true, active: false }).text).toMatch(/^Choose a template/);
    expect(previewState({ creating: false, active: false, lastTurn: null }).text).toBe("Describe what the report should show.");
  });
});
