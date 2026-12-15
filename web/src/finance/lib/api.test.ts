import { afterEach, describe, expect, it } from "vitest";
import { z } from "zod";
import { api, ApiError, isForbidden, queryString } from "./api";

const real = globalThis.fetch;
afterEach(() => {
  globalThis.fetch = real;
});

type Call = { url: string; init: RequestInit };

/** A hand-written fetch: records what it was asked and answers with `answer`. */
function fakeFetch(answer: () => Response | Promise<Response>) {
  const calls: Call[] = [];
  globalThis.fetch = ((url: string, init: RequestInit) => {
    calls.push({ url, init });
    return Promise.resolve(answer());
  }) as typeof fetch;
  return calls;
}

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

describe("the engine API", () => {
  it("is reached through Brain's forwarder, with no persona header", async () => {
    const calls = fakeFetch(() => json({ ok: true }));
    await api("/me", z.object({ ok: z.boolean() }));
    expect(calls[0].url).toBe("/brain/data/engine/v1/me");
    expect(Object.keys(calls[0].init.headers as Record<string, string>).map((k) => k.toLowerCase())).not.toContain("x-syncra-persona");
  });
  it("turns the error envelope into an ApiError", async () => {
    fakeFetch(() => json({ error: { code: "model_unavailable", message: "No model is configured." } }, 503));
    await expect(api("/conversations/x/messages", z.object({}))).rejects.toMatchObject({ code: "model_unavailable", status: 503 });
  });
  it("reads a problem+json refusal as a refusal, not a failure", async () => {
    fakeFetch(() => json({ code: "forbidden", detail: "No access to receivables." }, 403));
    const error = await api("/x", z.object({})).catch((e: unknown) => e);
    expect(isForbidden(error)).toBe(true);
    expect((error as ApiError).message).toBe("No access to receivables.");
  });
  it("gives a plain refusal when a 403 has no body", async () => {
    fakeFetch(() => new Response("", { status: 403 }));
    const error = await api("/x", z.object({})).catch((e: unknown) => e);
    expect(isForbidden(error)).toBe(true);
    expect((error as ApiError).message).toBe("Your role does not include this.");
  });
  it("refuses a response that does not match the contract", async () => {
    fakeFetch(() => json({ value: "x" }));
    await expect(api("/x", z.object({ value: z.number() }))).rejects.toMatchObject({ code: "response_contract" });
  });
  it("reports an interrupted connection", async () => {
    globalThis.fetch = (() => Promise.reject(new Error("offline"))) as typeof fetch;
    await expect(api("/x", z.object({}))).rejects.toBeInstanceOf(ApiError);
  });
  it("encodes page filters", () => {
    expect(queryString({ business: "Facilities Management", project: "", period: "year_to_date" })).toBe(
      "?business=Facilities+Management&period=year_to_date",
    );
  });
});
