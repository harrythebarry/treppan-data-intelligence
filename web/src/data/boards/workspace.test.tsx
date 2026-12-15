import { act } from 'react';
import { afterEach, describe, expect, it } from 'vitest';
import { byText, click, mountDataApp, settle, type, unmountAll, waitFor } from '../test/renderData';

afterEach(unmountAll);

const headings = (app: HTMLElement) => [...app.querySelectorAll('main .di-cardhead h2')].map((h) => h.textContent);
const panelGroup = (app: HTMLElement, name: string) => [...(byText(app, '.di-bpanel h4', name)?.parentElement?.querySelectorAll('a') ?? [])].map((a) => a.textContent);

describe('the Databoards workspace', () => {
  it('lists the CFO’s boards by section, in the panel and on the page', async () => {
    const { app } = await mountDataApp('/data/boards');
    await waitFor(() => !!app.querySelector('main table'));
    expect(app.querySelector('main h1')?.textContent).toBe('Databoards');
    expect(headings(app)).toEqual(['Following', 'My boards', 'Department', 'Group']);
    /* Boards the CFO does not own are View only for her, in the panel as on the page and in the board view. */
    expect(panelGroup(app, 'Following')).toEqual(['Receivables and collectionsview only', 'Cash positionview only', 'Close & complianceview only']);
    expect(panelGroup(app, 'My boards')).toEqual(['Group position by company']);
    expect(panelGroup(app, 'Department')).toEqual(['Finance · weeklyview only']);
    const weekly = byText(app, 'main tr', /Finance · weekly/)!;
    expect(weekly.textContent).toContain('View only');
    expect(byText(app, 'main tr', /Group position by company/)?.textContent).not.toContain('View only');
    expect(app.querySelector('main')?.textContent).toContain('Data as of 21 Nov 2026, 06:10');
  });

  it('follows a board for the person and moves it into Following', async () => {
    const { app, repos } = await mountDataApp('/data/boards');
    await waitFor(() => !!app.querySelector('main table'));
    await click(app.querySelector('[aria-label="Follow Board pack, November"]'));
    await waitFor(() => panelGroup(app, 'Following').includes('Board pack, November'));
    expect(document.querySelector('.di-toasts')?.textContent).toContain('Following “Board pack, November”');
    expect((await repos.boards.get('pack')).following).toBe(true);
    /* The Group section is empty only because its boards are followed: it says where they are. */
    expect(byText(app, 'main section, main .di-card', /^Group/)?.textContent ?? app.textContent).toContain('The company and group boards shared with you are all under Following.');
  });

  it('shows a Team member an empty Following section with what to do', async () => {
    const { app } = await mountDataApp('/data/boards', 'emp');
    await waitFor(() => !!app.querySelector('main table'));
    expect(headings(app)[0]).toBe('Following');
    expect(app.textContent).toContain('Follow a board to keep it here.');
  });

  it('restores a board the person deleted from Recently deleted', async () => {
    const { app, repos } = await mountDataApp('/data/boards');
    const g = await repos.boards.get('group');
    await act(async () => {
      await repos.boards.remove('group', g.version);
    });
    await settle();
    await waitFor(() => !!byText(app, 'main .di-cardhead h2', 'Recently deleted'));
    await click(app.querySelector('[aria-label="Restore board Group position by company"]'));
    await waitFor(() => panelGroup(app, 'My boards').includes('Group position by company'));
    expect(document.querySelector('.di-toasts')?.textContent).toContain('Board “Group position by company” restored');
  });
});

describe('making a new board', () => {
  async function openNew() {
    const ctx = await mountDataApp('/data/boards');
    await click(byText(ctx.app, '.di-bpanel button', /New board/));
    await settle();
    return { ...ctx, sheet: document.querySelector<HTMLElement>('.di-sheet')! };
  }

  it('refuses a blank board without a title or with a figure in it', async () => {
    const { sheet } = await openNew();
    await click(byText(sheet, 'button', 'Create a blank board'));
    expect(sheet.textContent).toContain('Give the board a title.');
    await type(byText(sheet, 'label', /^Title/)!.querySelector('input')!, 'Top 5 projects');
    await click(byText(sheet, 'button', 'Create a blank board'));
    expect(sheet.textContent).toContain('A title names people and directions, never a figure.');
  });

  it('creates a blank board and opens it, in My boards', async () => {
    const { app, sheet, repos } = await openNew();
    await type(byText(sheet, 'label', /^Title/)!.querySelector('input')!, 'Tréppan collections');
    await click(byText(sheet, 'button', 'Create a blank board'));
    await waitFor(() => app.querySelector('.di-bhead h1')?.textContent === 'Tréppan collections');
    expect(document.querySelector('.di-sheet')).toBeNull();
    expect(app.textContent).toContain('This page is empty');
    expect(panelGroup(app, 'My boards')).toContain('Tréppan collections');
    expect((await repos.boards.list()).find((b) => b.title === 'Tréppan collections')?.owner).toBe('rania');
  });

  it('builds a board from a sentence, and says when it recognises no figure', async () => {
    const { app, sheet } = await openNew();
    const box = byText(sheet, 'label', /^Say what the board should show/)!.querySelector('textarea')!;
    await type(box, 'something pleasant');
    await click(byText(sheet, 'button', 'Build the board'));
    await settle();
    expect(sheet.textContent).toContain('No figure recognised');
    await type(box, 'Collections by project against plan and the overdue instalments');
    await click(byText(sheet, 'button', 'Build the board'));
    await waitFor(() => !!app.querySelector('.di-bhead'));
    expect(app.querySelector('.di-bhead')?.textContent).toContain('Built from');
    /* Focus lands on the new board's title, not the page body. */
    await waitFor(() => document.activeElement === app.querySelector('.di-bhead h1'));
  });

  it('gives a sentence board a title and description without any figure', async () => {
    const { app, sheet } = await openNew();
    await type(byText(sheet, 'label', /^Say what the board should show/)!.querySelector('textarea')!, 'Collections below 90% by project, overdue above AED 5,000,000');
    await click(byText(sheet, 'button', 'Build the board'));
    await waitFor(() => app.querySelector('.di-bhead h1')?.textContent === 'Collections by project, overdue');
    expect(app.querySelector('.di-bhead')?.textContent).toContain('Built from: “Collections by project, overdue”');
    expect(document.querySelector('.di-toasts')?.textContent).not.toMatch(/\d|%/);
    expect(document.title).not.toMatch(/\d|%/);
    expect([...app.querySelectorAll('.di-board .di-w h2')].map((h) => h.textContent)).toEqual(expect.arrayContaining(['Collections vs plan', 'Overdue instalments']));
  });

  it('duplicates a board into a copy the person owns', async () => {
    const { app, sheet } = await openNew();
    const select = byText(sheet, 'label', /^Board/)!.querySelector('select')!;
    expect(select.value).toBe('recv');
    await click(byText(sheet, 'button', 'Duplicate'));
    await waitFor(() => app.querySelector('.di-bhead h1')?.textContent === 'Copy of Receivables and collections');
    expect(app.querySelector('.di-bhead')?.textContent).toContain('Owner you');
  });
});

describe('the template gallery', () => {
  it('says each template’s owner, certification and the tiles locked for the person, and uses one', async () => {
    const { app } = await mountDataApp('/data/boards/templates', 'emp');
    await waitFor(() => app.querySelectorAll('.di-tpl').length === 10);
    const cash = byText(app, '.di-tpl', /Cash position/)!;
    expect(cash.textContent).toContain('owner Treasury');
    expect(cash.textContent).toContain('Certified tiles');
    expect(cash.textContent).toContain('4 locked for you');
    await click(app.querySelector('[aria-label="Use the template Delivery against plan"]'));
    await waitFor(() => app.querySelector('.di-bhead h1')?.textContent === 'Delivery against plan');
    expect(document.querySelector('.di-toasts')?.textContent).toContain('created from the template');
    await waitFor(() => document.activeElement === app.querySelector('.di-bhead h1'));
  });

  it('says the data is unavailable, with Try again, when the widget library fails to load', async () => {
    const { app, repos } = await mountDataApp('/data/boards');
    const { DataError } = await import('../../features/data/errors');
    repos.figures.widgets = () => Promise.reject(new DataError('data_unavailable'));
    await click(byText(app, '.di-bpanel a', /^Templates/));
    await waitFor(() => app.textContent?.includes('Data unavailable') ?? false);
    expect(app.querySelector('[aria-busy="true"][aria-label="Loading templates"]')).toBeNull();
    expect(byText(app, 'button', 'Try again')).toBeTruthy();
  });
});
