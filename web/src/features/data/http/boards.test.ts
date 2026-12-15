import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { createMockDataRepositories } from '../mock';
import { DataError } from '../errors';
import { extendedBoards, WAIT } from './boards';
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

/** Answers each call in turn, the last one for good. */
function answers(...bodies: { status?: number; body: unknown }[]) {
  const calls: Call[] = [];
  const fetcher = async (path: string, init: RequestInit = {}) => {
    const { status = 200, body } = bodies[Math.min(calls.length, bodies.length - 1)];
    calls.push({ path, init });
    return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
  };
  return { calls, boards: extendedBoards(createHttpDataRepositories({ fetcher }).boards)! };
}

describe('what the engine adds to Databoards', () => {
  const was = { ...WAIT };
  beforeEach(() => Object.assign(WAIT, { every: 1 }));
  afterEach(() => Object.assign(WAIT, was));

  it('is offered by the engine and not by the mocks', () => {
    expect(extendedBoards(createHttpDataRepositories({ fetcher: fake().fetcher }).boards)).not.toBeNull();
    expect(extendedBoards(createMockDataRepositories({ fresh: true, latency: 0 }).boards)).toBeNull();
  });

  it('follows a sentence to the board it made', async () => {
    const { calls, boards } = answers({ status: 202, body: { job: 'j 1', status: 'working' } }, { body: { job: 'j 1', status: 'working' } }, { body: { job: 'j 1', status: 'ready', board: { id: 'b9' } } });
    expect(await boards.createFromSentence('Overdue by project')).toMatchObject({ id: 'b9' });
    expect(calls.map((c) => c.path)).toEqual(['/brain/data/v1/boards:from-sentence', '/brain/data/v1/boards/designs/j%201', '/brain/data/v1/boards/designs/j%201']);
  });

  it('throws a failed design with its code and words, and gives up waiting with a reason', async () => {
    const down = answers({ status: 202, body: { job: 'j', status: 'working' } }, { body: { job: 'j', status: 'failed', code: 'data_unavailable', detail: 'No model is set up.' } });
    const e = (await down.boards.shapePreview('b1', 'p1', 'add cash').catch((x: unknown) => x)) as DataError;
    expect([e.code, e.message]).toEqual(['data_unavailable', 'No model is set up.']);
    WAIT.atMost = 40;
    const slow = answers({ body: { job: 'j', status: 'working' } });
    expect(((await slow.boards.createFromSentence('Cash').catch((x: unknown) => x)) as DataError).message).toContain('longer than usual');
  });

  it('answers the changes a shape offers, to be applied with the board’s version', async () => {
    const change = { kind: 'add' as const, widget: 'w-ar-open', text: 'Add receivables', route: 'certified' as const };
    const { calls, boards } = answers({ status: 202, body: { job: 'j', status: 'working' } }, { body: { job: 'j', status: 'ready', changes: [change] } }, { body: { id: 'b1' } });
    const found = await boards.shapePreview('b1', 'p1', 'add receivables');
    expect(found).toEqual([change]);
    await boards.shapeApply('b1', 'p1', found, 4);
    expect(calls[2].path).toBe('/brain/data/v1/boards/b1:apply');
    expect(header(calls[2], 'If-Match')).toBe('4');
  });

  it('exports in the background and fetches the file from the engine API, by path and never as a link with a token', async () => {
    const { calls, boards } = answers({ status: 202, body: { job: 'j', export: 'e1', status: 'working' } }, { body: { job: 'j', export: 'e1', status: 'ready' } });
    const file = await boards.exportPage('b1', 'p1', 'xlsx', { company: 'Trading' });
    expect(bodyOf(calls[0])).toEqual({ page: 'p1', format: 'xlsx', filters: { company: 'Trading' } });
    expect(boards.filePath(file)).toBe('/brain/data/engine/v1/exports/e1/download');
  });

  it('publishes to a place, counts who is there, and sends every change with its version and key', async () => {
    const { calls, boards } = fake2();
    await boards.audience('b1', { scope: 'company', ref: 'co 1', name: 'One' });
    await boards.publish('b1', { scope: 'company', ref: 'co 1', name: 'One' }, 3);
    await boards.setDefault('c1', true, 2);
    await boards.unpublish('c1', 5);
    await boards.certify('b1', 6);
    await boards.restoreVersion('b1', 2, 7);
    expect(calls[0].path).toBe('/brain/data/v1/boards/b1/audience?scope=company&ref=co%201');
    expect(bodyOf(calls[1])).toEqual({ scope: 'company', ref: 'co 1' });
    expect(calls.slice(1).map((c) => [c.path.split('/').pop(), header(c, 'If-Match')])).toEqual([['b1:publish', '3'], ['c1:default', '2'], ['c1:unpublish', '5'], ['b1:certify', '6'], ['b1:restore-version', '7']]);
    expect(calls.slice(1).every((c) => !!header(c, 'Idempotency-Key'))).toBe(true);
  });

  it('keeps a person’s sending per board, and the weekly brief without one', async () => {
    const { calls, boards } = fake2();
    const when = { cadence: 'weekly' as const, hour: 8, weekday: 0, channels: ['app' as const] };
    await boards.subscribe('b1', when);
    await boards.subscribe(null, when);
    expect(calls.map((c) => `${c.init.method} ${c.path}`)).toEqual(['PUT /brain/data/v1/boards/b1/subscription', 'PUT /brain/data/v1/weekly-brief/subscription']);
  });
});

function fake2() {
  const { calls, fetcher } = fake();
  return { calls, boards: extendedBoards(createHttpDataRepositories({ fetcher }).boards)! };
}
