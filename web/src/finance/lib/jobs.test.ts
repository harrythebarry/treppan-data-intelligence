import { describe, expect, it } from "vitest";
import { jobEvents, stageLabel, terminal } from "./jobs";

const streamOf = (text: string, chunk = 7) =>
  new Response(
    new ReadableStream({
      start(controller) {
        const bytes = new TextEncoder().encode(text);
        for (let i = 0; i < bytes.length; i += chunk) controller.enqueue(bytes.slice(i, i + chunk));
        controller.close();
      },
    }),
  );

const collect = async (response: Response) => {
  const out: { name: string; data: unknown }[] = [];
  for await (const e of jobEvents(response)) out.push(e);
  return out;
};

describe("a job's event stream, read with fetch", () => {
  it("names each payload by the event line before it, across chunk boundaries", async () => {
    const text = [
      "id: 1",
      "event: progress",
      'data: {"stage":"planning_query"}',
      "",
      ": heartbeat",
      "",
      "id: 2",
      "event: answer",
      'data: {"detail":{"attempt":1}}',
      "",
      "event: done",
      'data: {"status":"succeeded"}',
      "",
    ].join("\n");
    expect(await collect(streamOf(text))).toEqual([
      { name: "progress", data: { stage: "planning_query" } },
      { name: "answer", data: { detail: { attempt: 1 } } },
      { name: "done", data: { status: "succeeded" } },
    ]);
  });
  it("passes a payload that is not JSON on as null instead of failing the stream", async () => {
    expect(await collect(streamOf("event: progress\ndata: not json\n"))).toEqual([{ name: "progress", data: null }]);
  });
  it("labels stages in words and knows which statuses end a job", () => {
    expect(stageLabel("planning_query")).toBe("Preparing the calculation");
    expect(stageLabel("something_new")).toBe("Working on your request");
    expect(terminal("succeeded")).toBe(true);
    expect(terminal("running")).toBe(false);
  });
});
