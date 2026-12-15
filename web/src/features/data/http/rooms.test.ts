import { describe, expect, it } from 'vitest';
import { createHttpDataRepositories } from './index';
import { createHttpRoomsRepository, extendedRooms, roomEvents, type RoomEvent } from './rooms';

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

describe('what the data engine adds to rooms', () => {
  const gather = async (source: AsyncIterable<RoomEvent>) => {
    const out: RoomEvent[] = [];
    for await (const e of source) out.push(e);
    return out;
  };

  it('reads the live feed, skipping its beats and anything it does not know', async () => {
    async function* lines() {
      yield* ['event: open', '{"seq": 3}', ': here', 'event: change', '{"seq": 4}', 'event: other', '{"seq": 9}', 'not json', 'event: end', '{"reason": "removed"}'];
    }
    expect(await gather(roomEvents(lines()))).toEqual([
      { name: 'open', seq: 3 },
      { name: 'change', seq: 4 },
      { name: 'end', reason: 'removed' },
    ]);
  });

  it('opens the feed with the session, and refuses with the engine’s own reason', async () => {
    const paths: string[] = [];
    const answers = [new Response('event: open\ndata: {"seq": 1}\n\n'), json({ code: 'forbidden', detail: 'You are not a member of this room.' }, 403)];
    const r = createHttpRoomsRepository({ call: async () => undefined as never, all: async () => [] }, async (path, init) => {
      paths.push(`${path} ${new Headers(init?.headers).get('Accept')}`);
      return answers.shift()!;
    });
    const signal = new AbortController().signal;
    expect(await gather(r.events('t/t', signal))).toEqual([{ name: 'open', seq: 1 }]);
    await expect(gather(r.events('t/t', signal))).rejects.toMatchObject({ code: 'forbidden' });
    expect(paths[0]).toBe('/brain/data/v1/rooms/t%2Ft/events text/event-stream');
  });

  it('posts an answer by its id, proposes tasks with a decision, and sets a meeting with If-Match', async () => {
    const { calls, fetcher } = fake();
    const rooms = extendedRooms(createHttpDataRepositories({ fetcher }).rooms)!;
    await rooms.post('tt', { answer: 'a1', evidence: [] });
    await rooms.proposeDecision('tt', 'Hold it', [], [{ title: 'Call the buyers', owner: 'hana', due: '2099-01-10', target: 80, direction: 'min' }]);
    await rooms.proposeDecision('tt', 'Hold it', []);
    await rooms.setMeeting('tt', { series: 's1', meetsAt: '2099-01-10T06:00:00Z', everyDays: 7 }, 5);
    await rooms.dropMeeting('tt', 6);
    expect(calls.map((c) => `${c.init.method} ${c.path}`)).toEqual([
      'POST /brain/data/v1/rooms/tt/messages',
      'POST /brain/data/v1/rooms/tt/decision',
      'POST /brain/data/v1/rooms/tt/decision',
      'PUT /brain/data/v1/rooms/tt/meeting',
      'DELETE /brain/data/v1/rooms/tt/meeting',
    ]);
    const bodies = calls.slice(0, 4).map((c) => JSON.parse(String(c.init.body)));
    expect(bodies[0]).toEqual({ answer: 'a1', evidence: [] });
    expect(bodies[1].tasks).toHaveLength(1);
    expect(bodies[2]).toEqual({ text: 'Hold it', evidence: [] });
    expect([header(calls[3], 'If-Match'), header(calls[4], 'If-Match')]).toEqual(['5', '6']);
  });
});
