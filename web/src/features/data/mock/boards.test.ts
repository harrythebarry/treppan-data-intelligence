import { describe, expect, it } from 'vitest';
import { DataError } from '../errors';
import type { PersonaId } from '../types';
import { createMockDataRepositories } from './index';

const repos = (persona: PersonaId = 'cfo') => createMockDataRepositories({ fresh: true, latency: 0, persona });

async function code(p: Promise<unknown>): Promise<string> {
  try {
    await p;
  } catch (e) {
    if (e instanceof DataError) return e.code;
    throw e;
  }
  return 'resolved';
}

/** The reader owns a seeded board (as if it had been transferred to them): only an owner changes a board. */
const own = (r: ReturnType<typeof repos>, id: string, owner = 'rania') => {
  r.store.boards.find((b) => b.id === id)!.owner = owner;
};

/** What the audit says happened to an object (role changes share ids with boards in the seed: left out). */
const actions = async (r: ReturnType<typeof repos>, id: string) =>
  (await r.access.audit({ objectId: id })).items.filter((e) => e.object.type !== 'role').map((e) => e.action);

describe('the mock Databoards repository: creating boards', () => {
  it('creates a blank board owned by the reader, in My boards, and audits it', async () => {
    const r = repos();
    const b = await r.boards.create({ title: '  Tréppan collections ', description: 'Weekly view' });
    expect(b).toMatchObject({ title: 'Tréppan collections', owner: 'rania', scope: 'mine', certified: false, following: false, followers: 0, description: 'Weekly view' });
    expect(b.pages).toHaveLength(1);
    expect(await actions(r, b.id)).toEqual(['board.created']);
  });

  it('refuses an empty title and a figure in a title', async () => {
    const r = repos();
    expect(await code(r.boards.create({ title: '  ' }))).toBe('invalid');
    expect(await code(r.boards.create({ title: 'Collections at 82%' }))).toBe('figure_in_title');
  });

  it('builds a board from a sentence, figure tiles first, and says what it was built from', async () => {
    const b = await repos().boards.createFromSentence('collections by project against plan, worst 5, and the ageing');
    const tiles = b.pages[0].widgets.map((w) => w.widget);
    expect(tiles).toEqual(expect.arrayContaining(['w-collections', 'w-coll-project', 'w-ageing']));
    expect(b.pages[0].widgets[0].size).toBe('kpi');
    expect(b.title).not.toMatch(/\d/);
    expect(b.description).toContain('Built from');
  });

  it('keeps every figure out of a sentence board’s title and description, comparisons and units included', async () => {
    const b = await repos().boards.createFromSentence('Collections below 90% by project, overdue above AED 5,000,000');
    expect(b.title).toBe('Collections by project, overdue');
    expect(b.description).toBe('Built from: “Collections by project, overdue”');
    expect(`${b.title} ${b.description}`).not.toMatch(/\d|%|AED/);
  });

  it('refuses a sentence that names no figure', async () => {
    const e = await repos().boards.createFromSentence('something nice for Monday').catch((x: DataError) => x);
    expect(e).toBeInstanceOf(DataError);
    expect((e as DataError).code).toBe('invalid');
    expect((e as DataError).message).toMatch(/No figure recognised/);
  });

  it('creates a board from a template with its tiles and question', async () => {
    const b = await repos().boards.createFromTemplate('t-recv');
    expect(b.title).toBe('Receivables and collections');
    expect(b.description).toBe('Are buyers paying on time, by project?');
    expect(b.pages[0].widgets.map((w) => w.widget)).toEqual(['w-collections', 'w-ar', 'w-coll-project', 'w-overdue']);
  });

  it('duplicates any board the reader can open into a copy they own, with every page', async () => {
    const r = repos('ceo');
    const copy = await r.boards.duplicate('recv');
    expect(copy).toMatchObject({ title: 'Copy of Receivables and collections', owner: 'yusuf', scope: 'mine', certified: false });
    expect(copy.pages.map((p) => p.name)).toEqual(['Overview', 'By project', 'Ageing']);
    const src = await r.boards.get('recv');
    expect(copy.pages[0].id).not.toBe(src.pages[0].id);
    expect(copy.pages[0].widgets[0].id).not.toBe(src.pages[0].widgets[0].id);
  });
});

describe('the mock Databoards repository: following is per person', () => {
  it('answers following and followers for the reader', async () => {
    const r = repos();
    expect((await r.boards.get('recv')).following).toBe(true);
    r.setPreviewAs('ceo');
    const recv = await r.boards.get('recv');
    expect(recv.following).toBe(false);
    expect(recv.followers).toBe(3);
    expect((await r.boards.get('pack')).following).toBe(true);
  });

  it('follows and unfollows for one person only, audits it, and counts it on Home', async () => {
    const r = repos('ceo');
    expect((await r.home.summary()).modules.boards.count).toBe(2);
    const b = await r.boards.follow('recv');
    expect(b).toMatchObject({ following: true, followers: 4 });
    expect((await r.home.summary()).modules.boards.count).toBe(3);
    await r.boards.follow('recv');
    expect((await r.boards.get('recv')).followers).toBe(4);
    r.setPreviewAs('emp');
    expect((await r.boards.get('recv')).following).toBe(false);
    r.setPreviewAs('ceo');
    expect((await r.boards.unfollow('recv')).following).toBe(false);
    r.setPreviewAs('cfo');
    expect(await actions(r, 'recv')).toEqual(['board.unfollowed', 'board.followed']);
  });
});

describe('the mock Databoards repository: managing and deleting', () => {
  it('renames, describes and sets the default page, auditing a rename as board.renamed', async () => {
    const r = repos();
    const b = await r.boards.get('group');
    const next = await r.boards.update(b.id, { title: 'Group by company', description: '', defaultPage: 0 }, b.version);
    expect(next).toMatchObject({ title: 'Group by company', version: b.version + 1 });
    expect(next.description).toBeUndefined();
    expect(await actions(r, b.id)).toEqual(['board.renamed']);
    expect(await code(r.boards.update(b.id, { defaultPage: 4 }, next.version))).toBe('invalid');
  });

  it('lets only the owner change a board: a data administrator transfers it instead of editing it', async () => {
    const r = repos('ceo');
    const cash = await r.boards.get('cash');
    expect(await code(r.boards.update('cash', { title: 'Cash' }, cash.version))).toBe('not_owner');
    r.setPreviewAs('cfo');
    expect(await code(r.boards.update('cash', { title: 'Cash, group' }, cash.version))).toBe('not_owner');
    expect(await code(r.boards.addPage('cash', 'More', cash.version))).toBe('not_owner');
    expect(await code(r.boards.shapeApply('cash', 'cash-p1', [{ kind: 'add', widget: 'w-ageing', text: '', route: 'certified' }], cash.version))).toBe('not_owner');
    expect(await code(r.boards.removeWidget('cash', 'cash-p1', cash.pages[0].widgets[0].id, cash.version))).toBe('not_owner');
    expect((await r.boards.get('cash')).version).toBe(cash.version);
  });

  it('gives an administrator one answer on a locked department board: every change, adding a tile included, is refused', async () => {
    const r = repos('cfo');
    const w = await r.boards.get('weekly');
    expect(await code(r.boards.addPage('weekly', 'Extra', w.version))).toBe('not_owner');
    expect(await code(r.boards.addWidget('weekly', 'w-ap'))).toBe('not_owner');
    expect(await code(r.boards.moveWidget('weekly', 'weekly-p1', w.pages[0].widgets[0].id, 1, w.version))).toBe('not_owner');
    r.setPreviewAs('hod');
    expect(await code(r.boards.addWidget('weekly', 'w-ap'))).toBe('resolved');
  });

  it('refuses to delete a certified board after an administrator transfers it to themselves, and refuses that transfer', async () => {
    const r = repos('cfo');
    const cash = await r.boards.get('cash');
    expect(cash.certifiedBy).toBe('omar');
    expect(await code(r.boards.transfer('cash', 'rania', cash.version))).toBe('forbidden');
    /* Even when she owns it some other way, owning it is not certifying it. */
    own(r, 'cash');
    const mine = await r.boards.get('cash');
    const e = (await r.boards.remove('cash', mine.version).catch((x: unknown) => x)) as DataError;
    expect(e.code).toBe('not_owner');
    expect(e.message).toMatch(/certifying owner/);
    expect(await code(r.boards.get('cash'))).toBe('resolved');
  });

  it('lets an administrator transfer another person’s board to someone else', async () => {
    const r = repos('cfo');
    const pack = await r.boards.get('pack');
    const t = await r.boards.transfer('pack', 'leena', pack.version);
    expect(t).toMatchObject({ owner: 'leena', certified: true, certifiedBy: 'omar' });
    r.setPreviewAs('ceo');
    expect(await code(r.boards.transfer('pack', 'omar', t.version))).toBe('not_owner');
  });

  it('clears a board’s certification when a tile that is not a certified KPI goes on it, and audits it', async () => {
    const r = repos('cfo');
    own(r, 'recv');
    let b = await r.boards.get('recv');
    b = await r.boards.addWidget('recv', 'w-ageing', { pageId: 'recv-p2' });
    expect(b).toMatchObject({ certified: true, certifiedBy: 'hana' });
    const [change] = await r.boards.shapePreview('recv', 'recv-p2', 'compare with last year');
    expect(change.route).toBe('composed');
    b = await r.boards.shapeApply('recv', 'recv-p2', [change], b.version);
    expect(b.certified).toBe(false);
    expect(b.certifiedBy).toBeUndefined();
    expect((await actions(r, 'recv')).slice(0, 2)).toEqual(['board.shaped', 'board.uncertified']);
  });

  it('restores a deleted board only for the person who deleted it, or a data administrator', async () => {
    const r = repos('cfo');
    const g = await r.boards.get('group');
    await r.boards.remove('group', g.version);
    r.setPreviewAs('emp');
    expect(await code(r.boards.restore('group'))).toBe('forbidden');
    r.setPreviewAs('cfo');
    expect(await code(r.boards.restore('group'))).toBe('resolved');
  });

  it('restores a page or a tile only for the board’s owner', async () => {
    const r = repos('cfo');
    let b = await r.boards.addPage('group', 'Extra', (await r.boards.get('group')).version);
    const extra = b.pages[1];
    await r.boards.removePage('group', extra.id, b.version);
    b = await r.boards.get('group');
    const tile = b.pages[0].widgets[0];
    await r.boards.removeWidget('group', b.pages[0].id, tile.id, b.version);
    /* A Team member cannot bring back the CFO's page or tile. */
    r.setPreviewAs('emp');
    expect(await code(r.boards.restorePage('group', extra.id))).toBe('not_owner');
    expect(await code(r.boards.restoreWidget('group', tile.id))).toBe('not_owner');
    /* Nor can an owner of another board, through their own board. */
    own(r, 'group', 'karim');
    r.setPreviewAs('hod');
    expect(await code(r.boards.restoreWidget('weekly', tile.id))).toBe('not_found');
    expect(await code(r.boards.restoreWidget('group', tile.id))).toBe('resolved');
    expect(await code(r.boards.restorePage('group', extra.id))).toBe('resolved');
  });

  it('soft-deletes the reader’s own board and restores it with its pages', async () => {
    const r = repos();
    const b = await r.boards.get('group');
    const del = await r.boards.remove(b.id, b.version);
    expect(del).toMatchObject({ type: 'board', id: 'group' });
    expect(await code(r.boards.get('group'))).toBe('not_found');
    expect((await r.access.deleted()).find((d) => d.id === 'group')?.name).toBe('Group position by company');
    const back = await r.boards.restore('group');
    expect(back.pages[0].widgets).toHaveLength(5);
    expect(await actions(r, 'group')).toEqual(['board.restored', 'board.deleted']);
  });

  it('refuses to delete another person’s board, saying when it is certified', async () => {
    const r = repos();
    const recv = await r.boards.get('recv');
    const e = (await r.boards.remove('recv', recv.version).catch((x: unknown) => x)) as DataError;
    expect(e.code).toBe('not_owner');
    expect(e.message).toMatch(/certified: only its certifying owner/);
    expect(await code(r.boards.get('recv'))).toBe('resolved');
  });

  it('refuses to delete a board whose copy is published, until it is unpublished', async () => {
    const r = repos();
    r.store.boards.push({ ...structuredClone(r.store.boards.find((b) => b.id === 'cash')!), id: 'cash-pub', publishedFrom: 'group', owner: 'rania' });
    const g = await r.boards.get('group');
    expect(await code(r.boards.remove('group', g.version))).toBe('invalid');
  });

  it('transfers ownership to a person (a private board then leaves the old owner’s list), refuses the current owner, and audits it', async () => {
    const r = repos();
    const b = await r.boards.create({ title: 'Handover' });
    expect(await code(r.boards.transfer(b.id, 'rania', b.version))).toBe('invalid');
    expect(await code(r.boards.transfer(b.id, 'nobody', b.version))).toBe('invalid');
    const t = await r.boards.transfer(b.id, 'omar', b.version);
    expect(t.owner).toBe('omar');
    /* A board only its owner sees leaves the old owner's list. */
    expect((await r.boards.list()).some((x) => x.id === b.id)).toBe(false);
    r.setPreviewAs('emp');
    expect(await code(r.boards.get(b.id))).toBe('not_found');
    r.setPreviewAs('cfo');
    expect((await r.access.audit({ objectId: b.id })).items[0].action).toBe('board.transferred');
  });
});

describe('the mock Databoards repository: pages', () => {
  it('adds a page, empty or from a template, and refuses a figure in its name', async () => {
    const r = repos();
    let b = await r.boards.get('group');
    b = await r.boards.addPage(b.id, 'By project', b.version);
    expect(b.pages.at(-1)).toMatchObject({ name: 'By project', widgets: [] });
    b = await r.boards.addPage(b.id, '', b.version, { template: 't-vat' });
    expect(b.pages.at(-1)?.name).toBe('VAT');
    expect(b.pages.at(-1)?.widgets.map((w) => w.widget)).toEqual(['w-vat', 'w-vat-returns']);
    expect(await code(r.boards.addPage(b.id, 'Top 5', b.version))).toBe('figure_in_title');
  });

  it('renames a page, refusing an empty name', async () => {
    const r = repos();
    own(r, 'recv');
    const b = await r.boards.get('recv');
    expect(await code(r.boards.updatePage('recv', 'recv-p2', { name: ' ' }, b.version))).toBe('invalid');
    const next = await r.boards.updatePage('recv', 'recv-p2', { name: 'Projects' }, b.version);
    expect(next.pages[1].name).toBe('Projects');
  });

  it('moves a page and keeps the default page pointing at the same page', async () => {
    const r = repos();
    own(r, 'recv');
    let b = await r.boards.get('recv');
    b = await r.boards.update('recv', { defaultPage: 1 }, b.version);
    b = await r.boards.movePage('recv', 'recv-p2', -1, b.version);
    expect(b.pages.map((p) => p.id)).toEqual(['recv-p2', 'recv-p1', 'recv-p3']);
    expect(b.pages[b.defaultPage].id).toBe('recv-p2');
    expect(await code(r.boards.movePage('recv', 'recv-p2', -1, b.version))).toBe('invalid');
  });

  it('deletes a page (not the last), and restores it in its place', async () => {
    const r = repos();
    own(r, 'recv');
    const b = await r.boards.get('recv');
    await r.boards.removePage('recv', 'recv-p2', b.version);
    expect((await r.boards.get('recv')).pages.map((p) => p.id)).toEqual(['recv-p1', 'recv-p3']);
    const back = await r.boards.restorePage('recv', 'recv-p2');
    expect(back.pages.map((p) => p.id)).toEqual(['recv-p1', 'recv-p2', 'recv-p3']);
    const g = await r.boards.get('group');
    expect(await code(r.boards.removePage('group', g.pages[0].id, g.version))).toBe('last_page');
  });

  it('brings a deleted default page back as the default page', async () => {
    const r = repos();
    own(r, 'recv');
    let b = await r.boards.update('recv', { defaultPage: 1 }, (await r.boards.get('recv')).version);
    await r.boards.removePage('recv', 'recv-p2', b.version);
    b = await r.boards.get('recv');
    expect(b.pages[b.defaultPage].id).toBe('recv-p1');
    b = await r.boards.restorePage('recv', 'recv-p2');
    expect(b.pages.map((p) => p.id)).toEqual(['recv-p1', 'recv-p2', 'recv-p3']);
    expect(b.pages[b.defaultPage].id).toBe('recv-p2');
  });
});

describe('the mock Databoards repository: tiles', () => {
  it('moves, resizes and removes a tile, and restores it where it was', async () => {
    const r = repos();
    let b = await r.boards.get('group');
    const p = b.pages[0];
    const chart = p.widgets.find((w) => w.widget === 'w-coll-company')!;
    b = await r.boards.moveWidget('group', p.id, chart.id, -1, b.version);
    expect(b.pages[0].widgets[3].widget).toBe('w-coll-company');
    b = await r.boards.resizeWidget('group', p.id, chart.id, 'wide', b.version);
    expect(b.pages[0].widgets[3].size).toBe('wide');
    expect(await code(r.boards.resizeWidget('group', p.id, p.widgets[0].id, 'wide', b.version))).toBe('invalid');
    await r.boards.removeWidget('group', p.id, chart.id, b.version);
    expect((await r.boards.get('group')).pages[0].widgets.some((w) => w.id === chart.id)).toBe(false);
    const back = await r.boards.restoreWidget('group', chart.id);
    expect(back.pages[0].widgets[3]).toMatchObject({ id: chart.id, position: 3 });
    expect(await actions(r, chart.id)).toEqual(['widget_ref.restored', 'widget_ref.deleted', 'widget.resized', 'widget.moved']);
  });

  it('refuses a stale version with the board as it is now', async () => {
    const r = repos();
    const b = await r.boards.get('group');
    await r.boards.moveWidget('group', b.pages[0].id, b.pages[0].widgets[1].id, -1, b.version);
    const e = (await r.boards.moveWidget('group', b.pages[0].id, b.pages[0].widgets[1].id, 1, b.version).catch((x: unknown) => x)) as DataError;
    expect(e.code).toBe('version_conflict');
    expect(e.current).toMatchObject({ version: b.version + 1 });
  });
});

describe('the mock Databoards repository: shape by prompt', () => {
  it('previews adds, changes and removals without changing anything, then applies them', async () => {
    const r = repos();
    own(r, 'recv');
    const b = await r.boards.get('recv');
    const preview = await r.boards.shapePreview('recv', 'recv-p1', 'Split collections by company, add the ageing, and remove the collections trend, % of plan');
    expect(preview.map((c) => c.kind)).toEqual(['change', 'add', 'remove']);
    expect(preview[0]).toMatchObject({ widget: 'w-coll-company', replaces: 'w-coll-project', route: 'certified' });
    expect((await r.boards.get('recv')).version).toBe(b.version);
    const next = await r.boards.shapeApply('recv', 'recv-p1', preview, b.version);
    const tiles = next.pages[0].widgets.map((w) => w.widget);
    expect(tiles).toContain('w-coll-company');
    expect(tiles).not.toContain('w-coll-project');
    expect(tiles).not.toContain('w-coll-trend');
    expect(tiles.at(-1)).toBe('w-ageing');
    expect(tiles.indexOf('w-coll-company')).toBe(4);
  });

  it('marks a composed tile by its route, and finds nothing in a sentence it does not know', async () => {
    const r = repos();
    const [c] = await r.boards.shapePreview('recv', 'recv-p1', 'compare with last year');
    expect(c).toMatchObject({ kind: 'change', widget: 'w-coll-lastyear', route: 'composed' });
    expect(await r.boards.shapePreview('recv', 'recv-p1', 'make it prettier')).toEqual([]);
  });
});

describe('the mock Databoards repository: drill to transactions', () => {
  it('drills an overdue instalment to its ledger, bank and mail lines', async () => {
    const d = await repos().boards.drill('w-overdue', 'TT-2304');
    expect(d).toMatchObject({ title: 'Instalment TT-2304', slice: 'Tréppan Tower' });
    expect(d.lines.map((l) => l.source)).toEqual(['Sales ledger', 'Bank', 'Mail']);
    expect(d.lines[0].amount).toBe(1120000);
  });

  it('refuses a Team member the lines outside their access, and an unknown row', async () => {
    expect(await code(repos('emp').boards.drill('w-overdue', 'TT-2304'))).toBe('out_of_scope');
    expect(await code(repos().boards.drill('w-overdue', 'XX-1'))).toBe('not_found');
    expect(await code(repos().boards.drill('w-free-cash', 'anything'))).toBe('not_found');
  });

  it('draws last year beside the project bars when the page compares with last year', async () => {
    const d = await repos().figures.widgetData('w-coll-project', { compare: 'last_year' });
    expect(d.kind === 'bar' && d.rows.every((x) => typeof x.compare === 'number')).toBe(true);
  });
});
