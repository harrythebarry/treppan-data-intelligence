import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { acceptTokens, getSessionSnapshot, resetSession, setSessionFetcher } from '../session';
import { getToken } from '../session/token';
import { authorizedFetch, streamLines } from './client';

type Call = { url: string; headers: Record<string, string> };
const realFetch = globalThis.fetch;
const jwt = (n: number) => `h.${btoa(JSON.stringify({ sub: 'p1', n }))}.s`;

/** The page's fetch, hand-written: records each call, answers by what the test says. */
function fakeFetch(answer: (c: Call, n: number) => Response) {
  const calls: Call[] = [];
  globalThis.fetch = (async (url: string, init: RequestInit = {}) => {
    const c = { url, headers: init.headers as Record<string, string> };
    calls.push(c);
    return answer(c, calls.length);
  }) as typeof fetch;
  return calls;
}

describe('authorizedFetch', () => {
  beforeEach(() => {
    resetSession();
    acceptTokens({ access_token: jwt(1), expires_in: 600 });
  });
  afterEach(() => {
    globalThis.fetch = realFetch;
    setSessionFetcher(null);
    resetSession();
  });

  it('sends the access token as a bearer token and keeps the caller’s headers', async () => {
    const calls = fakeFetch(() => new Response('{}'));
    await authorizedFetch('/brain/data/v1/kpis', { headers: { 'X-Data-Preview-As': 'ceo' } });
    expect(calls[0].url).toBe('/brain/data/v1/kpis');
    expect(calls[0].headers).toMatchObject({ Authorization: `Bearer ${jwt(1)}`, 'X-Data-Preview-As': 'ceo' });
  });

  it('renews once on a 401 and sends the call again with the new token', async () => {
    const calls = fakeFetch((c) => (c.headers.Authorization === `Bearer ${jwt(2)}` ? new Response('{"ok":true}') : new Response('', { status: 401 })));
    const refreshes: string[] = [];
    setSessionFetcher(async (url) => {
      refreshes.push(url);
      return new Response(JSON.stringify({ access_token: jwt(2), expires_in: 600 }));
    });
    const r = await authorizedFetch('/brain/data/v1/boards');
    expect(r.status).toBe(200);
    expect(calls).toHaveLength(2);
    expect(refreshes).toEqual(['/api/v1/auth/refresh']);
    expect(getToken()).toBe(jwt(2));
  });

  it('sends a read again after the wait a 429 asks for, twice at most, and never a write', async () => {
    const busy = (after: string) => new Response('', { status: 429, headers: { 'Retry-After': after } });
    let calls = fakeFetch((_, n) => (n < 3 ? busy('0') : new Response('{"ok":true}')));
    expect((await authorizedFetch('/brain/data/v1/access/me')).status).toBe(200);
    expect(calls).toHaveLength(3);
    calls = fakeFetch(() => busy('0'));
    expect((await authorizedFetch('/brain/data/v1/access/me')).status).toBe(429);
    expect(calls).toHaveLength(3);
    calls = fakeFetch(() => busy('0'));
    expect((await authorizedFetch('/brain/data/v1/boards', { method: 'POST' })).status).toBe(429);
    expect(calls).toHaveLength(1);
    /* A minute is too long to sit through: the page says so instead. */
    calls = fakeFetch(() => busy('60'));
    expect((await authorizedFetch('/brain/data/v1/access/me')).status).toBe(429);
    expect(calls).toHaveLength(1);
  });

  it('ends the session when the renewed call is refused too, and gives the 401 back', async () => {
    fakeFetch(() => new Response('', { status: 401 }));
    setSessionFetcher(async () => new Response(JSON.stringify({ access_token: jwt(2), expires_in: 600 })));
    const r = await authorizedFetch('/brain/data/v1/boards');
    expect(r.status).toBe(401);
    expect(getSessionSnapshot().status).toBe('out');
  });

  it('ends the session when Brain refuses the renewal, after one try only', async () => {
    const calls = fakeFetch(() => new Response('', { status: 401 }));
    let refreshes = 0;
    setSessionFetcher(async () => {
      refreshes += 1;
      return new Response('{}', { status: 401 });
    });
    const r = await authorizedFetch('/brain/data/v1/boards');
    expect(r.status).toBe(401);
    expect(calls).toHaveLength(1);
    expect(refreshes).toBe(1);
    expect(getSessionSnapshot().status).toBe('out');
  });

  it('hands back a streamed body piece by piece, before it has ended', async () => {
    let release: () => void = () => undefined;
    const gate = new Promise<void>((r) => (release = r));
    const enc = new TextEncoder();
    fakeFetch(
      () =>
        new Response(
          new ReadableStream<Uint8Array>({
            async start(c) {
              c.enqueue(enc.encode('{"step":1}\n{"ste'));
              await gate;
              c.enqueue(enc.encode('p":2}\n'));
              c.close();
            },
          }),
        ),
    );
    const r = await authorizedFetch('/brain/data/v1/ask', { method: 'POST' });
    const lines = streamLines(r);
    expect((await lines.next()).value).toBe('{"step":1}');
    release();
    expect((await lines.next()).value).toBe('{"step":2}');
    expect((await lines.next()).done).toBe(true);
  });
});

describe('streamLines', () => {
  it('reads server-sent data lines without the prefix and skips blanks', async () => {
    const r = new Response('data: {"a":1}\n\n: keep-alive\ndata: {"b":2}');
    const out: string[] = [];
    for await (const line of streamLines(r)) out.push(line);
    expect(out).toEqual(['{"a":1}', ': keep-alive', '{"b":2}']);
  });

  it('stops when the caller aborts', async () => {
    const ctl = new AbortController();
    const r = new Response(new ReadableStream<Uint8Array>({ start(c) { c.enqueue(new TextEncoder().encode('one\n')); } }));
    const out: string[] = [];
    for await (const line of streamLines(r, ctl.signal)) {
      out.push(line);
      ctl.abort();
    }
    expect(out).toEqual(['one']);
  });
});
