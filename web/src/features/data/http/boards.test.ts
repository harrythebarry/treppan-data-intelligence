import { describe, expect, it } from 'vitest';
import { createHttpDataRepositories } from './index';

type Call = { path: string; init: RequestInit };

function fake(body: unknown = { id: 'b1', pages: [{ id: 'p1' }] }) {
  const calls: Call[] = [];
  const fetcher = async (path: string, init: RequestInit = {}) => {
    calls.push({ path, init });
    return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } });
  };
  return { calls, fetcher };
}
const header = (c: Call, name: string) => (c.init.headers as Record<string, string>)[name];
const bodyOf = (c: Call) => JSON.parse(String(c.init.body)) as unknown;

describe('the HTTP Databoards repository', () => {
  it('adds a page from a template with the board’s version', async () => {
    const { calls, fetcher } = fake();
    await createHttpDataRepositories({ fetcher }).boards.addPage('b1', 'VAT', 7, { template: 't-vat' });
    expect(calls[0].path).toBe('/brain/data/v1/boards/b1/pages');
    expect(calls[0].init.method).toBe('POST');
    expect(bodyOf(calls[0])).toEqual({ name: 'VAT', template: 't-vat' });
    expect(header(calls[0], 'If-Match')).toBe('7');
  });

  it('resizes a tile with a PATCH on the tile', async () => {
    const { calls, fetcher } = fake();
    await createHttpDataRepositories({ fetcher }).boards.resizeWidget('b1', 'p1', 'wr 9', 'wide', 3);
    expect(calls[0].path).toBe('/brain/data/v1/boards/b1/pages/p1/widgets/wr%209');
    expect(calls[0].init.method).toBe('PATCH');
    expect(bodyOf(calls[0])).toEqual({ size: 'wide' });
    expect(header(calls[0], 'If-Match')).toBe('3');
  });

  it('drills a row to its transactions with the slicers as the query, ids encoded', async () => {
    const { calls, fetcher } = fake({ widget: 'w-overdue', row: 'TT/1', title: 'Instalment', where: '', slice: 'Group', lines: [] });
    await createHttpDataRepositories({ fetcher }).boards.drill('w-overdue', 'TT/1', { period: 'Oct', project: 'Tréppan Tower', cross: 'ignored' });
    expect(calls[0].path).toBe('/brain/data/v1/widgets/w-overdue/rows/TT%2F1/transactions?period=Oct&project=Tr%C3%A9ppan%20Tower');
    expect(calls[0].init.method).toBe('GET');
    expect(header(calls[0], 'Idempotency-Key')).toBeUndefined();
  });

  it('follows and unfollows with their own routes', async () => {
    const { calls, fetcher } = fake();
    const r = createHttpDataRepositories({ fetcher });
    await r.boards.follow('recv');
    await r.boards.unfollow('recv');
    expect(calls.map((c) => `${c.init.method} ${c.path}`)).toEqual(['POST /brain/data/v1/boards/recv:follow', 'POST /brain/data/v1/boards/recv:unfollow']);
  });
});
