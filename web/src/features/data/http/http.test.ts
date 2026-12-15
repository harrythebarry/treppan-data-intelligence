import { describe, expect, it } from 'vitest';
import { DataError } from '../errors';
import { createHttpDataRepositories } from './index';

type Call = { path: string; init: RequestInit };

function fake(answer: (c: Call) => Response) {
  const calls: Call[] = [];
  const fetcher = async (path: string, init: RequestInit = {}) => {
    const c = { path, init };
    calls.push(c);
    return answer(c);
  };
  return { calls, fetcher };
}
const json = (body: unknown, status = 200, type = 'application/json') => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': type } });
const header = (c: Call, name: string) => (c.init.headers as Record<string, string>)[name];

describe('the HTTP repositories', () => {
  it('call the planned routes with ids encoded, If-Match and an Idempotency-Key on writes', async () => {
    const { calls, fetcher } = fake(() => json({ type: 'board', id: 'a/b', restoreUntil: '2026-12-21T00:00:00Z' }));
    const r = createHttpDataRepositories({ fetcher });
    const out = await r.boards.remove('a/b', 4);
    expect(out.restoreUntil).toBe('2026-12-21T00:00:00Z');
    expect(calls[0].path).toBe('/brain/data/v1/boards/a%2Fb');
    expect(calls[0].init.method).toBe('DELETE');
    expect(header(calls[0], 'If-Match')).toBe('4');
    expect(header(calls[0], 'Idempotency-Key')).toBeTruthy();
  });

  it('send no Idempotency-Key on reads, and follow cursors', async () => {
    const { calls, fetcher } = fake((c) => (c.path.includes('cursor=c2') ? json({ items: [{ id: 2 }] }) : json({ items: [{ id: 1 }], next: 'c2' })));
    const r = createHttpDataRepositories({ fetcher });
    const lenses = await r.lens.lenses();
    expect(lenses).toEqual([{ id: 1 }, { id: 2 }]);
    expect(calls).toHaveLength(2);
    expect(header(calls[0], 'Idempotency-Key')).toBeUndefined();
  });

  it('put every object under /brain/data/v1', async () => {
    const { calls, fetcher } = fake(() => json({ items: [] }));
    const r = createHttpDataRepositories({ fetcher });
    await r.lens.alerts();
    await r.evidence.playbooks();
    expect(calls.map((c) => c.path.split('?')[0])).toEqual(['/brain/data/v1/me/alerts', '/brain/data/v1/playbooks']);
  });

  it('map problem+json codes to typed errors, with the current object on a conflict', async () => {
    const { fetcher } = fake(() => json({ code: 'is_record', detail: 'Closed rooms are kept.' }, 409, 'application/problem+json'));
    const r = createHttpDataRepositories({ fetcher });
    await expect(r.rooms.remove('tt', 1)).rejects.toMatchObject({ code: 'is_record', status: 409, message: 'Closed rooms are kept.' });
    const conflict = fake(() => json({ code: 'version_conflict', current: { id: 'recv', version: 7 } }, 409));
    await expect(createHttpDataRepositories({ fetcher: conflict.fetcher }).boards.update('recv', { title: 'x' }, 6)).rejects.toMatchObject({ code: 'version_conflict', current: { version: 7 } });
  });

  it('map a status without a code, and a request that never came back', async () => {
    const down = fake(() => new Response('', { status: 503 }));
    await expect(createHttpDataRepositories({ fetcher: down.fetcher }).figures.widgetData('w-dso')).rejects.toMatchObject({ code: 'data_unavailable' });
    const off = createHttpDataRepositories({ fetcher: async () => Promise.reject(new TypeError('offline')) });
    await expect(off.home.summary()).rejects.toBeInstanceOf(DataError);
    await expect(off.home.summary()).rejects.toMatchObject({ code: 'network' });
  });

  it('send the previewed persona and tell listeners after writes only', async () => {
    const { calls, fetcher } = fake(() => json({}));
    const r = createHttpDataRepositories({ fetcher });
    let told = 0;
    r.onChange(() => (told += 1));
    r.setPreviewAs('hod');
    await r.home.summary();
    await r.boards.follow('recv');
    expect(header(calls[0], 'X-Data-Preview-As')).toBe('hod');
    expect(told).toBe(2);
  });

  it('read a missing evidence description as none', async () => {
    const { fetcher } = fake(() => json({ code: 'not_found' }, 404));
    expect(await createHttpDataRepositories({ fetcher }).evidence.evidenceDescription('FIN-41')).toBeNull();
  });
});
