/**
 * One set of rules for every method of `BoardsRepository`, held against the mocks on every run and against a running
 * engine when one is named:
 *
 *   TDI_LIVE=http://localhost:5201 npx vitest run src/data/boards/contract.test.ts
 *
 * The address is a development web app (devbrain signs the people in). The boards it makes are deleted again.
 */
import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import type { BoardsRepository } from '../../features/data/boards.repository';
import { DataError } from '../../features/data/errors';
import { createHttpDataRepositories } from '../../features/data/http';
import { extendedBoards } from '../../features/data/http/boards';
import { createMockDataRepositories } from '../../features/data/mock';
import type { DataRepositories } from '../../features/data';
import type { PersonaId, Widget } from '../../features/data/types';

const METHODS: (keyof BoardsRepository)[] = [
  'list', 'get', 'templates', 'create', 'createFromTemplate', 'createFromSentence', 'duplicate', 'update', 'remove', 'restore', 'transfer', 'follow', 'unfollow', 'addPage', 'updatePage', 'movePage',
  'removePage', 'restorePage', 'addWidget', 'moveWidget', 'resizeWidget', 'removeWidget', 'restoreWidget', 'shapePreview', 'shapeApply', 'drill',
];

interface World {
  rania: DataRepositories;
  yusuf: DataRepositories;
  yousef: DataRepositories;
  /** Clears what the run made. */
  close(): Promise<void>;
}

async function mockWorld(): Promise<World> {
  const r = createMockDataRepositories({ fresh: true, latency: 0, persona: 'cfo' });
  /* One store, read as whoever is asked: the persona is set before each call. */
  const as = (persona: PersonaId): DataRepositories => {
    const wrap = <T extends object>(repo: T): T =>
      new Proxy(repo, {
        get(t, k, self) {
          const f = Reflect.get(t, k, self) as unknown;
          return typeof f === 'function' ? (...a: unknown[]) => (r.setPreviewAs(persona), (f as (...x: unknown[]) => unknown).apply(t, a)) : f;
        },
      });
    return { ...r, boards: wrap(r.boards), figures: wrap(r.figures) } as DataRepositories;
  };
  return { rania: as('cfo'), yusuf: as('ceo'), yousef: as('emp'), close: async () => undefined };
}

async function engineWorld(origin: string): Promise<World> {
  const as = async (id: string): Promise<DataRepositories> => {
    const signed = await fetch(`${origin}/brain/dev/sign-in`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ person: id }) });
    const { access_token: token } = (await signed.json()) as { access_token: string };
    return createHttpDataRepositories({ fetcher: (path: string, init: RequestInit = {}) => fetch(origin + path, { ...init, headers: { ...(init.headers as Record<string, string>), Authorization: `Bearer ${token}` } }) });
  };
  const [rania, yusuf, yousef] = await Promise.all([as('rania'), as('yusuf'), as('yousef')]);
  return {
    rania,
    yusuf,
    yousef,
    close: async () => {
      for (const r of [rania, yusuf, yousef]) {
        for (const b of await r.boards.list()) if (b.title.includes(MARK) && !b.publishedFrom) await r.boards.remove(b.id, b.version).catch(() => undefined);
      }
    },
  };
}

const MARK = 'contract check';

async function refusal(p: Promise<unknown>): Promise<DataError> {
  const got = await p.then(
    () => null,
    (e: unknown) => e,
  );
  if (got === null) throw new Error('It was allowed');
  expect(got).toBeInstanceOf(DataError);
  return got as DataError;
}

function contract(name: string, open: () => Promise<World>): void {
  describe(`Databoards repository, ${name}`, () => {
    const used = new Set<string>();
    let w: World;
    let boards: BoardsRepository;
    let kpi: Widget;
    let charts: Widget[];
    const fresh = (title = 'Board') => boards.create({ title: `${title}, ${MARK}`, description: 'Made by the contract test' });
    /** A board with a figure tile and two charts on its one page. */
    const filled = async () => {
      const b = await fresh();
      await boards.addWidget(b.id, kpi.id);
      await boards.addWidget(b.id, charts[0].id, { pageId: b.pages[0].id });
      return boards.addWidget(b.id, charts[1].id, { size: 'half', ownFilters: { project: 'Tréppan Tower' } });
    };

    beforeAll(async () => {
      w = await open();
      boards = new Proxy(w.rania.boards, {
        get: (t, k, self) => (used.add(String(k)), Reflect.get(t, k, self) as unknown),
      });
      const all = (await w.rania.figures.widgets());
      kpi = all.find((x) => x.type === 'kpi')!;
      charts = all.filter((x) => x.type === 'bar' || x.type === 'line').slice(0, 2);
      expect([kpi, ...charts].every(Boolean)).toBe(true);
    }, 60_000);
    afterAll(async () => {
      await w?.close();
      expect(METHODS.filter((m) => !used.has(m))).toEqual([]);
    }, 60_000);

    it('creates a blank board, private to its owner, and lists and opens it only for them', async () => {
      const b = await fresh('Blank');
      expect(b).toMatchObject({ owner: 'rania', scope: 'mine', certified: false, following: false, followers: 0, defaultPage: 0 });
      expect(b.pages).toHaveLength(1);
      expect((await boards.list()).some((x) => x.id === b.id)).toBe(true);
      expect(await boards.get(b.id)).toMatchObject({ id: b.id, version: b.version });
      expect((await w.yusuf.boards.list()).some((x) => x.id === b.id)).toBe(false);
      expect((await refusal(w.yusuf.boards.get(b.id))).code).toBe('not_found');
    });

    it('refuses an empty title and a figure in a title', async () => {
      expect((await refusal(boards.create({ title: '  ' }))).code).toBe('invalid');
      expect((await refusal(boards.create({ title: 'Collections at 82%' }))).code).toBe('figure_in_title');
    });

    it('creates from a template with its tiles and question', async () => {
      const t = (await boards.templates()).find((x) => x.widgets.length > 1)!;
      const b = await boards.createFromTemplate(t.id, `From a template, ${MARK}`);
      expect(b).toMatchObject({ owner: 'rania', scope: 'mine', description: t.question });
      expect(b.pages[0].widgets.map((x) => x.widget)).toEqual(t.widgets);
      expect((await refusal(boards.createFromTemplate('no-such-template'))).code).toBe('not_found');
    });

    it('builds from a sentence without a figure in its words, or says there is no model to read it', async () => {
      const b = await boards.createFromSentence('Collections below 90% by project').catch((e: DataError) => e);
      if (b instanceof DataError) expect(b.code).toBe('data_unavailable');
      else expect(`${b.title} ${b.description}`).not.toMatch(/\d|%/);
    });

    it('duplicates with every page and tile, as new ones', async () => {
      const b = await filled();
      const copy = await boards.duplicate(b.id);
      expect(copy).toMatchObject({ title: `Copy of ${b.title}`, owner: 'rania', scope: 'mine' });
      expect(copy.pages[0].widgets.map((x) => x.widget)).toEqual(b.pages[0].widgets.map((x) => x.widget));
      expect(copy.pages[0].id).not.toBe(b.pages[0].id);
    });

    it('updates with the version read, and answers a stale one with the board as it is', async () => {
      const b = await fresh('Before');
      const next = await boards.update(b.id, { title: `After, ${MARK}` }, b.version);
      expect(next).toMatchObject({ title: `After, ${MARK}`, version: b.version + 1 });
      const e = await refusal(boards.update(b.id, { title: `Late, ${MARK}` }, b.version));
      expect(e.code).toBe('version_conflict');
      expect(e.current).toMatchObject({ id: b.id, version: next.version });
      expect((await refusal(boards.update(b.id, { defaultPage: 4 }, next.version))).code).toBe('invalid');
    });

    it('deletes softly and restores with its pages and tiles', async () => {
      const b = await filled();
      expect(await boards.remove(b.id, b.version)).toMatchObject({ type: 'board', id: b.id });
      expect((await refusal(boards.get(b.id))).code).toBe('not_found');
      expect((await boards.restore(b.id)).pages[0].widgets.map((x) => x.id)).toEqual(b.pages[0].widgets.map((x) => x.id));
    });

    it('transfers to a person, not to its owner or to nobody; the new owner holds it and the old one does not', async () => {
      const b = await fresh('Handover');
      expect((await refusal(boards.transfer(b.id, 'rania', b.version))).code).toBe('invalid');
      expect((await refusal(boards.transfer(b.id, 'nobody', b.version))).code).toBe('invalid');
      expect((await boards.transfer(b.id, 'yusuf', b.version)).owner).toBe('yusuf');
      expect((await boards.list()).some((x) => x.id === b.id)).toBe(false);
      expect((await w.yusuf.boards.get(b.id)).owner).toBe('yusuf');
    });

    it('follows and unfollows for the reader, once each', async () => {
      const b = await fresh('Followed');
      expect(await boards.follow(b.id)).toMatchObject({ following: true, followers: 1 });
      expect(await boards.follow(b.id)).toMatchObject({ following: true, followers: 1 });
      expect(await boards.unfollow(b.id)).toMatchObject({ following: false, followers: 0 });
    });

    it('adds, renames, moves, deletes and restores pages, keeping the default page the same page', async () => {
      let b = await fresh('Pages');
      b = await boards.addPage(b.id, 'By project', b.version);
      expect(b.pages.map((p) => p.name)[1]).toBe('By project');
      const t = (await boards.templates())[0];
      b = await boards.addPage(b.id, '', b.version, { template: t.id });
      expect(b.pages[2]).toMatchObject({ name: t.title });
      expect((await refusal(boards.addPage(b.id, 'Top 5', b.version))).code).toBe('figure_in_title');
      const second = b.pages[1].id;
      expect((await refusal(boards.updatePage(b.id, second, { name: ' ' }, b.version))).code).toBe('invalid');
      b = await boards.updatePage(b.id, second, { name: 'Projects' }, b.version);
      expect(b.pages[1].name).toBe('Projects');
      b = await boards.update(b.id, { defaultPage: 1 }, b.version);
      b = await boards.movePage(b.id, second, -1, b.version);
      expect(b.pages[0].id).toBe(second);
      expect(b.pages[b.defaultPage].id).toBe(second);
      expect((await refusal(boards.movePage(b.id, second, -1, b.version))).code).toBe('invalid');
      const order = b.pages.map((p) => p.id);
      expect(await boards.removePage(b.id, second, b.version)).toMatchObject({ id: second });
      b = await boards.get(b.id);
      expect(b.pages.map((p) => p.id)).toEqual(order.slice(1));
      b = await boards.restorePage(b.id, second);
      expect(b.pages.map((p) => p.id)).toEqual(order);
      expect(b.pages[b.defaultPage].id).toBe(second);
      const one = await fresh('One page');
      expect((await refusal(boards.removePage(one.id, one.pages[0].id, one.version))).code).toBe('last_page');
    });

    it('places, moves, resizes, removes and restores tiles', async () => {
      let b = await filled();
      const page = b.pages[0];
      expect(page.widgets.map((x) => x.widget)).toEqual([kpi.id, charts[0].id, charts[1].id]);
      expect(page.widgets[0].size).toBe('kpi');
      expect(page.widgets[2]).toMatchObject({ size: 'half', ownFilters: { project: 'Tréppan Tower' } });
      const last = page.widgets[2].id;
      b = await boards.moveWidget(b.id, page.id, last, -1, b.version);
      expect(b.pages[0].widgets[1].id).toBe(last);
      b = await boards.resizeWidget(b.id, page.id, last, 'wide', b.version);
      expect(b.pages[0].widgets[1].size).toBe('wide');
      expect((await refusal(boards.resizeWidget(b.id, page.id, page.widgets[0].id, 'wide', b.version))).code).toBe('invalid');
      await boards.removeWidget(b.id, page.id, last, b.version);
      expect((await boards.get(b.id)).pages[0].widgets.some((x) => x.id === last)).toBe(false);
      b = await boards.restoreWidget(b.id, last);
      expect(b.pages[0].widgets[1]).toMatchObject({ id: last, size: 'wide' });
      expect((await refusal(boards.addWidget(b.id, 'no-such-widget'))).code).toMatch(/not_found|invalid/);
    });

    it('previews a change without making it, or says there is no model; applies the changes it is given', async () => {
      let b = await filled();
      const page = b.pages[0].id;
      const preview = await boards.shapePreview(b.id, page, 'add the ageing').catch((e: DataError) => e);
      if (preview instanceof DataError) expect(preview.code).toBe('data_unavailable');
      else expect(preview.every((c) => !!c.route)).toBe(true);
      expect((await boards.get(b.id)).version).toBe(b.version);
      b = await boards.shapeApply(
        b.id,
        page,
        [
          { kind: 'remove', widget: charts[1].id, text: 'Remove it', route: 'certified' },
          { kind: 'add', widget: charts[1].id, text: 'Add it again', route: 'certified' },
        ],
        b.version,
      );
      expect(b.pages[0].widgets.map((x) => x.widget)).toEqual([kpi.id, charts[0].id, charts[1].id]);
    });

    it('refuses a change of somebody else’s board', async () => {
      const b = await filled();
      for (const r of [w.yusuf, w.yousef]) {
        const why = await refusal(r.boards.update(b.id, { title: `Taken, ${MARK}` }, b.version));
        expect(['not_owner', 'not_found']).toContain(why.code);
        expect(['not_owner', 'not_found', 'forbidden']).toContain((await refusal(r.boards.remove(b.id, b.version))).code);
      }
      expect((await boards.get(b.id)).version).toBe(b.version);
    });

    it('drills a row of a table to its records, and refuses a row that is not there', async () => {
      const tables = (await w.rania.figures.widgets()).filter((x) => x.type === 'table');
      let drilled = 0;
      for (const t of tables) {
        const data = await w.rania.figures.widgetData(t.id).catch(() => null);
        if (data?.kind !== 'table' || !data.rows.length) continue;
        const got = await boards.drill(t.id, String(data.rows[0][data.rowKey])).catch((e: DataError) => e);
        if (got instanceof DataError) continue;
        expect(got.lines.length).toBeGreaterThan(0);
        expect(got).toMatchObject({ widget: t.id });
        drilled += 1;
        expect((await refusal(boards.drill(t.id, 'no-such-row'))).code).toBe('not_found');
        /* The Team member's role does not open the records. */
        const his = await refusal(w.yousef.boards.drill(t.id, String(data.rows[0][data.rowKey])));
        expect(['out_of_scope', 'not_found']).toContain(his.code);
        break;
      }
      expect(drilled).toBe(1);
    }, 60_000);
  });
}

contract('the mocks', mockWorld);

const live = (globalThis as { process?: { env: Record<string, string | undefined> } }).process?.env.TDI_LIVE;
if (live) {
  contract('the engine', () => engineWorld(live));

  describe('what only the engine answers', () => {
    it('offers the extended methods', async () => {
      const { rania, close } = await engineWorld(live);
      const x = extendedBoards(rania.boards)!;
      expect(x).not.toBeNull();
      expect((await x.places()).length).toBeGreaterThan(0);
      await close();
    });
  });
}
