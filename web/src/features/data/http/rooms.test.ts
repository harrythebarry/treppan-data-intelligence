import { describe, expect, it } from 'vitest';
import { createHttpDataRepositories } from './index';

type Call = { path: string; init: RequestInit };

function fake(answer: (c: Call) => Response = () => json({})) {
  const calls: Call[] = [];
  const fetcher = async (path: string, init: RequestInit = {}) => {
    const c = { path, init };
    calls.push(c);
    return answer(c);
  };
  return { calls, fetcher };
}
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
const header = (c: Call, name: string) => (c.init.headers as Record<string, string>)[name];

describe('the HTTP Datarooms repository', () => {
  it('lists a view of rooms with its query, and a room’s tasks under the room', async () => {
    const { calls, fetcher } = fake(() => json({ items: [] }));
    const r = createHttpDataRepositories({ fetcher });
    await r.rooms.list('department');
    await r.rooms.list();
    await r.rooms.tasks('t/t');
    expect(calls[0].path).toMatch(/^\/brain\/data\/v1\/rooms\?view=department(&|$)/);
    expect(calls[1].path).not.toContain('view=');
    expect(calls[2].path).toMatch(/^\/brain\/data\/v1\/rooms\/t%2Ft\/tasks(\?|$)/);
  });

  it('attaches evidence and checks a claim on a message, as writes with an Idempotency-Key', async () => {
    const { calls, fetcher } = fake();
    const r = createHttpDataRepositories({ fetcher });
    await r.rooms.attachEvidence('tt', 'm/5', [{ kind: 'figure', ref: 'COLLECTIONS', label: 'The shared chart' }]);
    await r.rooms.checkClaim('tt', 'm5');
    expect(calls.map((c) => `${c.init.method} ${c.path}`)).toEqual(['POST /brain/data/v1/rooms/tt/messages/m%2F5/evidence', 'POST /brain/data/v1/rooms/tt/messages/m5:check']);
    expect(JSON.parse(String(calls[0].init.body))).toEqual({ evidence: [{ kind: 'figure', ref: 'COLLECTIONS', label: 'The shared chart' }] });
    expect(header(calls[1], 'Idempotency-Key')).toBeTruthy();
  });

  it('closes, reopens and hands over with If-Match, and posts data by reference only', async () => {
    const { calls, fetcher } = fake();
    const r = createHttpDataRepositories({ fetcher });
    await r.rooms.close('tt', 'tasks', 7);
    await r.rooms.reopen('tt', 8);
    await r.rooms.handover('tt', 'yusuf', 9);
    await r.rooms.post('tt', { text: 'For the record', data: { widget: 'w-collections', slice: 'Tréppan Tower', mode: 'live', days: 7 } });
    await r.rooms.filingOptions();
    expect(calls.map((c) => header(c, 'If-Match'))).toEqual(['7', '8', '9', undefined, undefined]);
    expect(JSON.parse(String(calls[0].init.body))).toEqual({ outcome: 'tasks' });
    expect(JSON.parse(String(calls[3].init.body)).data).toEqual({ widget: 'w-collections', slice: 'Tréppan Tower', mode: 'live', days: 7 });
    expect(calls[4].path).toBe('/brain/data/v1/rooms/filing-options');
  });

  it('closes and files in one write, and undoes a withdrawal or a removal on their own routes', async () => {
    const { calls, fetcher } = fake();
    const r = createHttpDataRepositories({ fetcher });
    await r.rooms.close('tt', 'none', 4, { kind: 'department', ref: 'Treasury' });
    await r.rooms.restoreDecision('tt');
    await r.rooms.restoreMember('tt', 'hana');
    await r.rooms.markRead('tt');
    expect(calls.map((c) => `${c.init.method} ${c.path}`)).toEqual([
      'POST /brain/data/v1/rooms/tt:close',
      'POST /brain/data/v1/rooms/tt/decision:restore',
      'POST /brain/data/v1/rooms/tt/members/hana:restore',
      'POST /brain/data/v1/rooms/tt:read',
    ]);
    expect(JSON.parse(String(calls[0].init.body))).toEqual({ outcome: 'none', filedUnder: { kind: 'department', ref: 'Treasury' } });
    expect(header(calls[0], 'If-Match')).toBe('4');
  });
});
