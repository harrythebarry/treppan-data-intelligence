import { vi } from "vitest";

/** A hand-written `fetch` for a test: answers by URL and records the calls. Not a mocking library. */
export function stubFetch(handler: (url: string, init?: RequestInit) => Response | Promise<Response> = () => new Response("{}", { status: 404 })) {
  const calls: { url: string; init?: RequestInit }[] = [];
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    calls.push({ url: String(url), init });
    return handler(String(url), init);
  });
  return calls;
}
