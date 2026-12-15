/** The screens the engine alone offers, over the mocks with a hand-written stand-in for what the engine adds. */
import { act } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { DataError } from '../../features/data/errors';
import type { BoardsExtended } from '../../features/data/http/boards';
import { createMockDataRepositories } from '../../features/data/mock';
import type { Board, BoardSubscription, FilterSet, PersonaId, Template } from '../../features/data/types';
import { byText, click, mountDataApp, settle, type, unmountAll, waitFor } from '../test/renderData';

afterEach(() => {
  unmountAll();
  vi.unstubAllGlobals();
});

function engine(persona: PersonaId = 'cfo', over: Partial<BoardsExtended> = {}) {
  const repos = createMockDataRepositories({ fresh: true, latency: 0, persona });
  const said: unknown[][] = [];
  const say = <T,>(name: string, answer: T) => (...a: unknown[]) => (said.push([name, ...a]), Promise.resolve(answer));
  const held: { copies: Board[]; sets: FilterSet[]; subs: BoardSubscription[] } = { copies: [], sets: [], subs: [] };
  const extra: Partial<BoardsExtended> = {
    deletedHere: () => Promise.resolve([]),
    others: () => Promise.resolve([]),
    places: () => Promise.resolve([{ scope: 'group', name: 'The group' }, { scope: 'department', ref: 'dep-fin', name: 'Group Finance' }]),
    audience: (_, p) => Promise.resolve({ members: p.scope === 'group' ? 8 : 3, noFinance: p.scope === 'group' ? 4 : 0, withoutBoards: 0, basis: 'People who have opened the app' }),
    copies: () => Promise.resolve(held.copies),
    publish: async (id, place, version) => {
      said.push(['publish', id, place.ref, version]);
      const own = await repos.boards.get(id);
      held.copies = [{ ...own, id: 'copy-1', scope: place.scope, scopeRef: place.ref, place: place.name, publishedFrom: id, publishedAt: own.updatedAt, version: 1, followers: 0 }];
      return { board: held.copies[0], audience: { members: 3, noFinance: 0, withoutBoards: 0, basis: '' } };
    },
    unpublish: say('unpublish', undefined),
    setDefault: say('setDefault', undefined),
    versions: () =>
      Promise.resolve([
        { version: 42, action: 'widget.added', by: 'rania', at: '2026-11-20T08:00:00Z', pages: [{ name: 'Overview', tiles: ['a', 'b'] }] },
        { version: 41, action: 'board.created', by: 'rania', at: '2026-11-19T08:00:00Z', pages: [{ name: 'Overview', tiles: ['a'] }] },
      ]),
    restoreVersion: async (id, wanted, version) => (said.push(['restoreVersion', id, wanted, version]), repos.boards.get(id)),
    filterSets: () => Promise.resolve(held.sets),
    saveFilters: async (_, name, filters) => {
      const made = { id: 'fs-1', name, filters, version: 1 };
      held.sets = [made];
      return made;
    },
    subscriptions: () => Promise.resolve(held.subs),
    subscribe: async (board, input) => {
      said.push(['subscribe', board, input]);
      const made: BoardSubscription = { id: 's1', kind: board ? 'board' : 'weekly_brief', ...(board ? { board } : {}), ...input, status: 'on', nextAt: '2026-11-30T04:00:00Z', version: 1 };
      held.subs = [made];
      return made;
    },
    makeTemplate: async (id, input) => (said.push(['makeTemplate', id, input]), { id: 'bt-1', question: '', widgets: [], title: input.title } as Template),
    workTiles: () => Promise.resolve([{ id: 'wk-department-dep-fin', title: 'Open work by project, Group Finance' }]),
    workData: () => Promise.resolve({ kind: 'bar', title: 'Open work by project, Group Finance', rows: [{ label: 'Year-end close', value: 7 }], note: 'Live from Brain, as you may read it.' }),
    exportPage: async (...a) => (said.push(['export', ...a]), { export: 'e1' }),
    filePath: (f) => `/brain/data/engine/v1/exports/${f.export}/download`,
    ...over,
  };
  Object.assign(repos.boards, extra);
  return { repos, said, held };
}

const dialog = () => document.querySelector<HTMLElement>('[role="dialog"]');
const inDialog = (text: string | RegExp) => byText(dialog()!, 'button', text);
const toasts = () => document.querySelector('.di-toasts')?.textContent ?? '';
async function choose(el: HTMLSelectElement | null | undefined, value: string) {
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value')!.set!.call(el, value);
    el!.dispatchEvent(new Event('change', { bubbles: true }));
  });
  await settle();
}
async function openBoard(e: ReturnType<typeof engine>, path = 'group', persona: PersonaId = 'cfo') {
  const ctx = await mountDataApp(`/data/boards/${path}`, persona, e.repos);
  await waitFor(() => !!byText(ctx.app, 'button', 'Share'));
  return ctx;
}

describe('publishing from Share', () => {
  it('says how many there see no figures before publishing, publishes to the chosen place, and lists the copy', async () => {
    const e = engine();
    const { app } = await openBoard(e);
    await click(byText(app, 'button', 'Share'));
    await waitFor(() => !!dialog()?.textContent?.includes('8 people there'));
    expect(dialog()!.textContent).toContain('4 of them see no finance figures');
    await choose(dialog()!.querySelector('select'), 'department:dep-fin');
    await waitFor(() => !!dialog()?.textContent?.includes('3 people there'));
    await click(inDialog('Publish'));
    await waitFor(() => !!dialog()?.textContent?.includes('Where it is published'));
    const { version } = await e.repos.boards.get('group');
    expect(e.said[0]).toEqual(['publish', 'group', 'dep-fin', version]);
    expect(toasts()).toContain('is published to Group Finance');
    expect(dialog()!.querySelector('.di-copies')?.textContent).toContain('Up to date');
  });

  it('asks before unpublishing', async () => {
    const e = engine();
    const own = await e.repos.boards.get('group');
    e.held.copies = [{ ...own, id: 'copy-1', scope: 'department', scopeRef: 'dep-fin', place: 'Group Finance', behind: true, version: 4 }];
    const { app } = await openBoard(e);
    await click(byText(app, 'button', 'Share'));
    await waitFor(() => !!document.querySelector('[aria-label="Unpublish it from Group Finance"]'));
    expect(dialog()!.textContent).toContain('Behind your board');
    await click(document.querySelector('[aria-label="Unpublish it from Group Finance"]'));
    expect(e.said).toEqual([]);
    await click([...document.querySelectorAll<HTMLElement>('[role="alertdialog"] button, [role="dialog"] button')].filter((b) => b.textContent === 'Unpublish').at(-1));
    await waitFor(() => e.said.length > 0);
    expect(e.said[0]).toEqual(['unpublish', 'copy-1', 4]);
  });

  it('tells a person whose role does not publish what to do instead', async () => {
    const { app } = await openBoard(engine('cfo', { places: () => Promise.resolve([]) }));
    await click(byText(app, 'button', 'Share'));
    await waitFor(() => !!dialog()?.textContent?.includes('Your role does not publish boards'));
    expect(inDialog('Publish')).toBeUndefined();
  });
});

describe('sending, history, filters and templates', () => {
  it('subscribes to a board with the day and the hour, and shows it on the workspace', async () => {
    const e = engine();
    const { app } = await openBoard(e);
    await click(byText(app, 'button', 'Subscribe'));
    await waitFor(() => !!dialog()?.querySelector('select'));
    expect(dialog()!.textContent).toContain('It never says an amount');
    await choose(dialog()!.querySelectorAll('select')[1], '3');
    await click(inDialog('Subscribe'));
    await waitFor(() => e.said.length > 0);
    expect(e.said[0]).toEqual(['subscribe', 'group', { cadence: 'weekly', hour: 8, weekday: 3, channels: ['app'] }]);
    await click(byText(app, '.di-bpanel a', /All boards/));
    await waitFor(() => !!app.querySelector('[aria-label="Scheduled sending"]'));
    expect(app.querySelector('[aria-label="Scheduled sending"]')?.textContent).toContain('Every Thursday at 08:00, Dubai time, in the app');
  });

  it('puts an earlier layout back after asking', async () => {
    const e = engine();
    const { app } = await openBoard(e);
    await openMenu(app, /Version history/);
    await waitFor(() => !!dialog()?.textContent?.includes('1 page, 1 tile'));
    await click([...dialog()!.querySelectorAll('button')].filter((b) => b.textContent === 'Put back').at(-1));
    await click(byText(document, 'button', 'Put it back'));
    await waitFor(() => e.said.length > 0);
    expect(e.said[0].slice(0, 3)).toEqual(['restoreVersion', 'group', 41]);
  });

  it('refuses a figure in a template’s name, then makes it', async () => {
    const e = engine();
    const { app } = await openBoard(e);
    await openMenu(app, /Make a template/);
    await waitFor(() => !!dialog()?.querySelector('input'));
    await type(dialog()!.querySelector('input')!, 'Cash below 50%');
    await click(inDialog('Make the template'));
    expect(dialog()!.textContent).toContain('never a figure');
    await type(dialog()!.querySelector('input')!, 'Cash watch');
    await click(inDialog('Make the template'));
    await waitFor(() => e.said.length > 0);
    expect(e.said[0]).toEqual(['makeTemplate', 'group', { title: 'Cash watch', question: '', shared: false }]);
  });

  it('saves the filters in force by name and puts them back later', async () => {
    const e = engine();
    const { app } = await openBoard(e, 'group?company=Trading');
    await click(byText(app, '[role="tab"]', 'Filters'));
    await waitFor(() => !!byText(app, 'h3', 'Your saved filters'));
    const box = byText(app, 'h3', 'Your saved filters')!.closest('section')!;
    await type(box.querySelector('input')!, 'Trading only');
    await click(byText(box, 'button', 'Save'));
    await waitFor(() => !!byText(box, 'button', /Trading only/));
    expect(e.held.sets[0]).toMatchObject({ name: 'Trading only', filters: { company: 'Trading' } });
  });
});

describe('export and work tiles', () => {
  it('fetches the file with the person’s sign-in and says why when it cannot be made', async () => {
    const asked: string[] = [];
    vi.stubGlobal('fetch', async (path: string) => (asked.push(path), new Response('x', { headers: { 'Content-Disposition': 'attachment; filename="board.pdf"' } })));
    URL.createObjectURL = () => 'blob:x';
    URL.revokeObjectURL = () => undefined;
    /* jsdom cannot follow a download. */
    document.addEventListener('click', (ev) => (ev.target as HTMLElement).closest('a[download]') && ev.preventDefault(), { once: false });
    const e = engine();
    const { app } = await openBoard(e);
    await click(byText(app, 'button', 'Export'));
    await waitFor(() => !!dialog());
    await click(inDialog('Export'));
    await waitFor(() => !dialog());
    expect(asked).toEqual(['/brain/data/engine/v1/exports/e1/download']);
    expect(toasts()).toContain('marked with your name and the date');
    e.repos.boards = Object.assign(e.repos.boards, { exportPage: () => Promise.reject(new DataError('data_unavailable', 'The file could not be made. Try again.')) });
    await click(byText(app, 'button', 'Export'));
    await waitFor(() => !!dialog());
    await click(inDialog('Export'));
    await waitFor(() => !!dialog()?.querySelector('[role="alert"]'));
    expect(dialog()!.querySelector('[role="alert"]')?.textContent).toBe('The file could not be made. Try again.');
  });

  it('draws Brain’s work on a board, and a closed one as closed', async () => {
    const work = async (e: ReturnType<typeof engine>) => {
      const b = e.repos.store.boards.find((x) => x.id === 'group')!;
      b.pages[0].widgets.push({ id: 'wr-work', widget: 'wk-department-dep-fin', position: 9, size: 'half', title: 'Open work by project, Group Finance' });
      const { app } = await openBoard(e);
      await waitFor(() => !!app.querySelector('.di-worktile .di-workbars, .di-worktile .di-lock, .di-worktile [class*="lock"]'));
      return app.querySelector('.di-worktile')!.textContent!;
    };
    expect(await work(engine())).toMatch(/Year-end close.*7 open tasks/);
    unmountAll();
    expect(await work(engine('cfo', { workData: () => Promise.reject(new DataError('out_of_scope')) }))).toContain('Brain does not open this work for you');
  });
});

async function openMenu(app: HTMLElement, item: RegExp) {
  const trigger = app.querySelector<HTMLElement>('[aria-label^="Board options"]')!;
  await act(async () => {
    trigger.dispatchEvent(new MouseEvent('pointerdown', { bubbles: true, button: 0 }));
    trigger.click();
  });
  await settle();
  await waitFor(() => !!byText(document, '[role="menuitem"]', item));
  await click(byText(document, '[role="menuitem"]', item));
}
