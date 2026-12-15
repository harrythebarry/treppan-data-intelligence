import { describe, expect, it, vi } from 'vitest';
import type { AskProgress } from '../types';
import { createHttpDataRepositories } from './index';

type Call = { path: string; init: RequestInit };
const json = (body: unknown, status = 200, type = 'application/json') => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': type } });
const lines = (...items: unknown[]) => new Response(items.map((i) => `${JSON.stringify(i)}\n`).join(''), { headers: { 'Content-Type': 'application/x-ndjson' } });
const CARD = { id: 'abc', route: 'certified', title: 'Collections rate', value: '70%', note: 'Certified', widget: 'w', kpi: 'COLLECTIONS', question: 'q' };

function repo(answer: (c: Call) => Response) {
  const calls: Call[] = [];
  const fetcher = async (path: string, init: RequestInit = {}) => {
    calls.push({ path, init });
    return answer({ path, init });
  };
  return { calls, ask: createHttpDataRepositories({ fetcher }).ask };
}

describe('the HTTP ask repository', () => {
  it('asks with the page context in the body, never in the address, and answers the finished card', async () => {
    const seen: AskProgress[] = [];
    const { ask, calls } = repo(() => lines({ type: 'stage', stage: 'reading', id: 'abc' }, { type: 'partial', words: ['The rate held.'] }, { type: 'wait' }, { type: 'answer', answer: CARD }));
    const a = await ask.ask('What is our rate?', { board: 'b1', filters: { company: ['Development'] } } as never, { onProgress: (p) => seen.push(p) });
    expect(a).toEqual(CARD);
    expect(calls).toHaveLength(1);
    expect(calls[0].path).toBe('/brain/data/v1/ask');
    expect(JSON.parse(String(calls[0].init.body))).toEqual({ question: 'What is our rate?', context: { board: 'b1', filters: { company: ['Development'] } } });
    expect((calls[0].init.headers as Record<string, string>)['Idempotency-Key']).toBeTruthy();
    expect(seen).toEqual([{ stage: 'reading' }, { words: ['The rate held.'] }]);
  });

  it('reads the answer by its id when the stream ends before it', async () => {
    vi.useFakeTimers();
    let reads = 0;
    const { ask, calls } = repo((c) => (c.path.endsWith('/ask') ? lines({ type: 'stage', stage: 'queued', id: 'abc' }, { type: 'working', id: 'abc' }) : json((reads += 1) < 2 ? { id: 'abc', status: 'working' } : CARD)));
    const answer = ask.ask('Why?');
    await vi.runAllTimersAsync();
    expect(await answer).toEqual(CARD);
    expect(calls.slice(1).map((c) => c.path.split('?')[0])).toEqual(['/brain/data/v1/ask/answers/abc', '/brain/data/v1/ask/answers/abc']);
    vi.useRealTimers();
  });

  it('throws the refusal with the questions that do have an answer, streamed or not', async () => {
    const current = { options: ['What is cash?'] };
    const streamed = repo(() => lines({ type: 'error', code: 'invalid', detail: 'No figure answers that.', current }));
    await expect(streamed.ask.ask('x')).rejects.toMatchObject({ code: 'invalid', current });
    const plain = repo(() => json({ code: 'out_of_scope', detail: 'Outside your access.', status: 403 }, 403, 'application/problem+json'));
    await expect(plain.ask.ask('x')).rejects.toMatchObject({ code: 'out_of_scope' });
  });

  it('stops waiting when the question is given up', async () => {
    const stop = new AbortController();
    const { ask } = repo(() => lines({ type: 'working', id: 'abc' }));
    const answer = ask.ask('x', undefined, { signal: stop.signal });
    setTimeout(() => stop.abort(), 5);
    await expect(answer).rejects.toMatchObject({ code: 'network' });
  });

  it('searches and suggests with the page it is on', async () => {
    const { ask, calls } = repo(() => json({ items: [] }));
    await ask.search('cash & bank');
    await ask.suggestions({ board: 'b1' });
    expect(calls[0].path).toMatch(/^\/brain\/data\/v1\/search\?q=cash(\+|%20)%26(\+|%20)bank/);
    expect(calls[1].path).toMatch(/^\/brain\/data\/v1\/ask\/suggestions\?board=b1/);
  });
});
