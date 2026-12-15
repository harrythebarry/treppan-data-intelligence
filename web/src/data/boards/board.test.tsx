import { afterEach, describe, expect, it } from 'vitest';
import { byText, click, mountDataApp, settle, type, unmountAll, waitFor } from '../test/renderData';

afterEach(unmountAll);

async function openBoard(id: string, persona: 'cfo' | 'ceo' | 'hod' | 'emp' = 'cfo', opts: { own?: boolean; path?: string } = {}) {
  const ctx = await mountDataApp(opts.path ?? `/data/boards/${id}`, persona);
  await waitFor(() => !!ctx.app.querySelector('.di-bhead'));
  if (opts.own) {
    /* Only an owner changes a board: the reader owns this one (as if it had been transferred to them). */
    const { act } = await import('react');
    await act(async () => {
      ctx.repos.store.boards.find((b) => b.id === id)!.owner = ctx.repos.store.me;
      ctx.repos.store.changed();
    });
    await waitFor(() => ctx.app.querySelector('.di-bhead')?.textContent?.includes('Owner you') ?? false);
  }
  await settle();
  return ctx;
}
const tiles = (app: HTMLElement) => [...app.querySelectorAll('.di-board .di-wgrid .di-w h2')].map((h) => h.textContent);
const menuItems = () => [...document.querySelectorAll('[role="menu"] [role="menuitem"]')] as HTMLElement[];
const item = (label: string | RegExp) => menuItems().find((m) => (typeof label === 'string' ? m.firstChild?.textContent === label : label.test(m.textContent ?? '')));
const dialog = () => document.querySelector<HTMLElement>('[role="alertdialog"]')!;
const toasts = () => document.querySelector('.di-toasts')?.textContent ?? '';
const select = async (app: HTMLElement, label: string, value: string) => {
  const el = byText(app, '.di-slicers label', new RegExp(`^${label}`))!.querySelector('select')!;
  const { act } = await import('react');
  await act(async () => {
    el.value = value;
    el.dispatchEvent(new Event('change', { bubbles: true }));
  });
  await settle();
};

describe('a board’s report view', () => {
  it('heads the board with its certification, owner, data date and toolbar', async () => {
    const { app } = await openBoard('recv');
    const head = app.querySelector('.di-bhead')!;
    expect(head.querySelector('h1')?.textContent).toBe('Receivables and collections');
    expect(head.textContent).toContain('Certified');
    expect(head.textContent).toContain('Owner Hana Qureshi · Group');
    expect(head.textContent).toContain('Data as of 21 Nov 2026, 06:10');
    expect([...head.querySelectorAll('[role="toolbar"] button')].map((b) => b.textContent)).toEqual(['Following', 'Edit', 'Export', 'Subscribe', 'Share', '']);
    expect(tiles(app)).toEqual(['Collections vs plan', 'Receivables overdue', 'Over 90 days', 'Days sales outstanding', 'Collections vs plan by project', 'Collections trend, % of plan', 'Overdue instalments']);
    expect(document.title).toContain('Receivables and collections');
  });

  it('keeps a certified board of someone else from being deleted, and says why', async () => {
    const { app } = await openBoard('recv');
    await click(app.querySelector('[aria-label="Board options for Receivables and collections"]'));
    const del = item('Delete board')!;
    expect(del.getAttribute('aria-disabled')).toBe('true');
    expect(del.textContent).toContain('Certified: only its certifying owner, Hana Qureshi, can delete it');
  });

  it('filters the page from a selected bar, and clears it', async () => {
    const { app } = await openBoard('recv');
    const rows = () => app.querySelectorAll('[aria-label="Overdue instalments"] tbody tr').length;
    expect(rows()).toBe(6);
    await click(byText(app, '[aria-label="Collections vs plan by project"] button.di-bar', /Tréppan Tower/));
    await waitFor(() => rows() === 3);
    const chip = byText(app, '.di-slicers button', /Selected: Tréppan Tower/)!;
    expect(chip).toBeTruthy();
    await click(chip);
    await waitFor(() => rows() === 6);
  });

  it('drills a table row to its transactions, and offers Raise task on its project', async () => {
    const { app } = await openBoard('recv');
    await click(app.querySelector('[aria-label="Overdue instalments"] tbody tr'));
    await waitFor(() => !!document.querySelector('.di-sheet table'));
    const sheet = document.querySelector<HTMLElement>('.di-sheet')!;
    expect(sheet.querySelector('h2')?.textContent).toBe('Instalment TT-2304');
    expect(sheet.textContent).toContain('Tréppan Tower · due 10 Oct');
    expect([...sheet.querySelectorAll('tbody td:first-child')].map((t) => t.textContent)).toEqual(['Sales ledger', 'Bank', 'Mail']);
    await click(byText(sheet, 'button', 'Raise task'));
    await settle();
    expect(document.querySelector('.di-sheet h2')?.textContent).toMatch(/Raise a task/i);
  });

  it('narrows the page by the company slicer, and compares with last year', async () => {
    const { app } = await openBoard('recv');
    const bars = () => [...app.querySelectorAll('[aria-label="Collections vs plan by project"] .di-bar > span:first-child')].map((s) => s.textContent);
    await waitFor(() => bars().length === 5);
    await select(app, 'Company', 'Fakhruddin Properties');
    await waitFor(() => bars().length === 2);
    expect(bars()).toEqual(['Maimoon Gardens', 'Hatimi Residences']);
    expect((byText(app, '.di-slicers label', /^Project/)!.querySelector('select')!.options.length)).toBe(3);
    await select(app, 'Compare with', 'last_year');
    await waitFor(() => !!app.querySelector('[aria-label="Collections vs plan by project"] .di-ly'));
    await click(byText(app, '.di-side [role="tab"]', 'Filters'));
    expect(app.querySelector('.di-side')?.textContent).toContain('is The same month last year');
    await click(byText(app, '.di-side button', 'Clear all filters'));
    await waitFor(() => bars().length === 5);
  });
});

describe('a board’s pages', () => {
  it('switches pages with the tabs', async () => {
    const { app } = await openBoard('recv');
    await click(byText(app, '.di-pagebar [role="tab"]', 'Ageing'));
    await waitFor(() => tiles(app).join() === 'Over 90 days,Overdue by age (AED M)');
    expect(byText(app, '.di-pagebar [role="tab"]', 'Ageing')?.getAttribute('aria-selected')).toBe('true');
  });

  it('deletes a page after asking, and Undo brings it back', async () => {
    const { app, repos } = await openBoard('recv', 'cfo', { own: true });
    await click(byText(app, '.di-pagebar [role="tab"]', 'By project'));
    await click(app.querySelector('[aria-label="Page options: By project"]'));
    await click(item('Delete page'));
    expect(dialog().querySelector('h2')?.textContent).toBe('Delete the page “By project”?');
    expect(dialog().textContent).toContain('2 tiles');
    await click(byText(dialog(), 'button', 'Delete page'));
    await waitFor(() => !byText(app, '.di-pagebar [role="tab"]', 'By project'));
    expect(toasts()).toContain('Page “By project” deleted');
    await click(byText(document.querySelector('.di-toasts')!, 'button', 'Undo'));
    await waitFor(() => !!byText(app, '.di-pagebar [role="tab"]', 'By project'));
    expect((await repos.boards.get('recv')).pages).toHaveLength(3);
  });

  it('keeps the last page: its Delete is disabled with the reason', async () => {
    const { app } = await openBoard('group');
    await click(app.querySelector('[aria-label="Page options: Overview"]'));
    const del = item('Delete page')!;
    expect(del.getAttribute('aria-disabled')).toBe('true');
    expect(del.textContent).toContain('A board keeps at least one page');
  });

  it('adds a page from a template and opens it', async () => {
    const { app } = await openBoard('group');
    await click(byText(app, '.di-pagebar button', /Add page/));
    const sheet = document.querySelector<HTMLElement>('.di-sheet')!;
    const start = byText(sheet, 'label', /^Start from/)!.querySelector('select')!;
    const { act } = await import('react');
    await act(async () => {
      start.value = 't-vat';
      start.dispatchEvent(new Event('change', { bubbles: true }));
    });
    await click(byText(sheet, 'button', 'Add page'));
    await waitFor(() => byText(app, '.di-pagebar [role="tab"]', 'VAT')?.getAttribute('aria-selected') === 'true');
    expect(tiles(app)).toEqual(['Net VAT', 'VAT returns']);
  });

  it('renames a page, refusing a figure in its name', async () => {
    const { app } = await openBoard('recv', 'cfo', { own: true });
    await click(app.querySelector('[aria-label="Page options: Overview"]'));
    await click(item('Rename page…'));
    const sheet = document.querySelector<HTMLElement>('.di-sheet')!;
    const name = byText(sheet, 'label', /^Page name/)!.querySelector('input')!;
    await type(name, 'Top 5');
    await click(byText(sheet, 'button', 'Save'));
    expect(sheet.textContent).toContain('never a figure');
    await type(name, 'Summary');
    await click(byText(sheet, 'button', 'Save'));
    await waitFor(() => !!byText(app, '.di-pagebar [role="tab"]', 'Summary'));
  });
});

describe('a board’s tiles', () => {
  it('moves a tile later from its menu', async () => {
    const { app } = await openBoard('group');
    await click(app.querySelector('[aria-label="More options for Free cash"]'));
    expect(item('Move earlier')?.getAttribute('aria-disabled')).toBe('true');
    await click(item('Move later'));
    await waitFor(() => tiles(app)[1] === 'Free cash');
  });

  it('removes a tile from the board after asking, and Undo puts it back in its place', async () => {
    const { app } = await openBoard('group');
    await click(app.querySelector('[aria-label="More options for Gross margin"]'));
    await click(item('Remove from this board'));
    expect(dialog().querySelector('h2')?.textContent).toBe('Remove “Gross margin” from this board?');
    await click(byText(dialog(), 'button', 'Remove tile'));
    await waitFor(() => !tiles(app).includes('Gross margin'));
    expect(toasts()).toContain('Removed “Gross margin” from this board');
    await click(byText(document.querySelector('.di-toasts')!, 'button', 'Undo'));
    await waitFor(() => tiles(app)[2] === 'Gross margin');
  });

  it('arranges tiles in edit mode: full width, and adds tiles from the library', async () => {
    const { app, repos } = await openBoard('group');
    await click(byText(app, '.di-bhead button', 'Edit'));
    await click(app.querySelector('[aria-label="Arrange Collections vs plan by company"] [aria-pressed]'));
    await waitFor(() => !!app.querySelector('.di-btile.wide'));
    expect((await repos.boards.get('group')).pages[0].widgets.at(-1)?.size).toBe('wide');
    await click(byText(app, '.di-hint button', 'Add tiles'));
    const sheet = document.querySelector<HTMLElement>('.di-sheet')!;
    const already = byText(sheet, 'label', /^Free cash/)!.querySelector('input')!;
    expect(already.disabled).toBe(true);
    await click(byText(sheet, 'label', /^Days sales outstanding/)!.querySelector('input'));
    await click(byText(sheet, 'button', 'Add 1 tile'));
    await waitFor(() => tiles(app).includes('Days sales outstanding'));
  });

  it('focuses one tile and shows it as a table', async () => {
    const { app } = await openBoard('group');
    await click(app.querySelector('[aria-label="More options for Collections vs plan by company"]'));
    await click(item('Focus on this tile'));
    const sheet = document.querySelector<HTMLElement>('.di-sheet')!;
    await waitFor(() => sheet.querySelector('h2')?.textContent === 'Collections vs plan by company');
    await click(byText(sheet, 'button', 'Show as table'));
    await waitFor(() => !!sheet.querySelector('.di-sheet-b table'));
    expect([...sheet.querySelectorAll('.di-sheet-b tbody td:first-child')].map((t) => t.textContent)).toEqual(['Tréppan Developments', 'Fakhruddin Properties']);
  });
});

describe('shaping a page with a sentence', () => {
  it('previews the changes, changes nothing on Discard, and applies them', async () => {
    const { app, repos } = await openBoard('recv', 'cfo', { own: true });
    const v = (await repos.boards.get('recv')).version;
    await type(byText(app, '.di-side label', /^Say how this page should change/)!.querySelector('textarea')!, 'Split collections by company and add the ageing');
    await click(byText(app, '.di-side button', 'Preview the change'));
    await waitFor(() => !!app.querySelector('[aria-label="Proposed changes"]'));
    const list = [...app.querySelectorAll('.di-shape li')].map((l) => l.textContent);
    expect(list).toEqual(['ChangeChange “Collections vs plan by project” to “Collections vs plan by company”Certified KPI', 'AddAdd “Overdue by age (AED M)”Certified KPI']);
    await click(byText(app, '.di-side button', 'Discard'));
    expect((await repos.boards.get('recv')).version).toBe(v);
    await click(byText(app, '.di-side button', 'Preview the change'));
    await waitFor(() => !!app.querySelector('[aria-label="Proposed changes"]'));
    await click(byText(app, '.di-side button', 'Apply'));
    await waitFor(() => tiles(app).includes('Overdue by age (AED M)'));
    expect(tiles(app)).toContain('Collections vs plan by company');
    expect(toasts()).toContain('Applied. Each new tile shows how it was built');
  });

  it('says when it recognises no change', async () => {
    const { app } = await openBoard('group');
    await type(byText(app, '.di-side label', /^Say how/)!.querySelector('textarea')!, 'make it nicer');
    await click(byText(app, '.di-side button', 'Preview the change'));
    await waitFor(() => app.querySelector('.di-side')?.textContent?.includes('No change recognised') ?? false);
  });
});

describe('managing a board', () => {
  it('renames it in Rename and settings, refusing a figure', async () => {
    const { app } = await openBoard('group');
    await click(app.querySelector('[aria-label="Board options for Group position by company"]'));
    await click(item('Rename and settings…'));
    const sheet = document.querySelector<HTMLElement>('.di-sheet')!;
    const title = byText(sheet, 'label', /^Title/)!.querySelector('input')!;
    await type(title, 'Group at 5 companies');
    await click(byText(sheet, 'button', 'Save'));
    expect(sheet.textContent).toContain('never a figure');
    await type(title, 'Group by company');
    await click(byText(sheet, 'button', 'Save'));
    await waitFor(() => app.querySelector('.di-bhead h1')?.textContent === 'Group by company');
    expect(toasts()).toContain('Board settings saved');
  });

  it('transfers a private board, which then leaves the person’s list', async () => {
    const { app, repos } = await openBoard('group');
    await click(app.querySelector('[aria-label="Board options for Group position by company"]'));
    await click(item('Transfer ownership…'));
    const sheet = document.querySelector<HTMLElement>('.di-sheet')!;
    await click(byText(sheet, 'button', 'Transfer…'));
    expect(sheet.textContent).toContain('Choose the new owner.');
    const to = byText(sheet, 'label', /^New owner/)!.querySelector('select')!;
    const { act } = await import('react');
    await act(async () => {
      to.value = 'omar';
      to.dispatchEvent(new Event('change', { bubbles: true }));
    });
    await click(byText(sheet, 'button', 'Transfer…'));
    /* It asks first, naming what the person loses, and says it cannot be undone from here. */
    expect(dialog().querySelector('h2')?.textContent).toBe('Transfer “Group position by company” to Omar Siddiqui?');
    expect(dialog().textContent).toContain('You cannot undo this yourself');
    expect(dialog().textContent).toContain('you will no longer see it');
    await click(byText(dialog(), 'button', 'Transfer'));
    await waitFor(() => app.querySelector('main h1')?.textContent === 'Databoards');
    expect(toasts()).toContain('Omar Siddiqui owns “Group position by company” now.');
    expect(toasts()).not.toMatch(/told/);
    expect((await repos.boards.list()).some((b) => b.id === 'group')).toBe(false);
  });

  it('deletes the person’s own board after asking, and Undo restores it', async () => {
    const { app, repos } = await openBoard('group');
    await click(app.querySelector('[aria-label="Board options for Group position by company"]'));
    await click(item('Delete board'));
    expect(dialog().querySelector('h2')?.textContent).toBe('Delete “Group position by company”?');
    expect(dialog().querySelector('[aria-label="What will be lost"]')?.textContent).toContain('5 tiles');
    await click(byText(dialog(), 'button', 'Delete board'));
    await waitFor(() => app.querySelector('main h1')?.textContent === 'Databoards');
    expect(toasts()).toContain('Board “Group position by company” deleted');
    expect(await repos.boards.list().then((l) => l.some((b) => b.id === 'group'))).toBe(false);
    await click(byText(document.querySelector('.di-toasts')!, 'button', 'Undo'));
    await settle();
    expect(await repos.boards.list().then((l) => l.some((b) => b.id === 'group'))).toBe(true);
  });

  it('says plainly when a board is not here', async () => {
    const { app } = await mountDataApp('/data/boards/nope');
    await waitFor(() => app.textContent?.includes('This board is not here') ?? false);
    expect(byText(app, 'a', 'Back to all boards')).toBeTruthy();
  });
});

describe('a board as a Team member sees it', () => {
  it('is view only, locks the finance tiles, and offers a copy instead of shaping', async () => {
    const { app } = await openBoard('recv', 'emp');
    const head = app.querySelector('.di-bhead')!;
    expect(head.textContent).toContain('View only');
    expect((byText(head, 'button', 'Edit') as HTMLButtonElement).disabled).toBe(true);
    expect(head.textContent).toContain('Only its owner, Hana Qureshi, can change it');
    await waitFor(() => app.querySelectorAll('.di-board .di-w .di-lock').length === 7);
    expect(app.querySelector('.di-board .di-kv')).toBeNull();
    expect(app.querySelector('.di-side')?.textContent).toContain('Duplicate it to shape your own copy');
    await click(app.querySelector('[aria-label="Board options for Receivables and collections"]'));
    expect(item('Delete board')?.getAttribute('aria-disabled')).toBe('true');
    expect(item('Transfer ownership…')?.getAttribute('aria-disabled')).toBe('true');
  });

  it('exports nothing outside their access, and says so', async () => {
    const { app } = await openBoard('recv', 'emp');
    await click(byText(app, '.di-bhead button', 'Export'));
    await settle();
    expect(toasts()).toContain('Nothing to export');
  });
});

describe('what an administrator may do on another person’s board', () => {
  it('shows a locked department board as View only everywhere, with Edit and Add page closed', async () => {
    const { app } = await openBoard('weekly');
    const head = app.querySelector('.di-bhead')!;
    expect(head.textContent).toContain('View only');
    expect((byText(head, 'button', 'Edit') as HTMLButtonElement).disabled).toBe(true);
    expect(byText(app, '.di-pagebar button', /Add page/)).toBeUndefined();
    expect(byText(app, '.di-bpanel a', /Finance · weekly/)?.textContent).toContain('view');
    await click(app.querySelector('[aria-label="Board options for Finance · weekly"]'));
    expect(item('Add a page…')?.getAttribute('aria-disabled')).toBe('true');
    expect(item('Transfer ownership…')?.getAttribute('aria-disabled')).toBeNull();
  });

  it('keeps a certified board from being taken over: no transfer to herself, and Delete stays closed', async () => {
    const { app } = await openBoard('cash');
    await click(app.querySelector('[aria-label="Board options for Cash position"]'));
    expect(item('Delete board')?.textContent).toContain('Certified: only its certifying owner, Omar Siddiqui, can delete it');
    await click(item('Transfer ownership…'));
    await waitFor(() => !!document.querySelector('.di-sheet select'));
    const options = [...document.querySelectorAll<HTMLOptionElement>('.di-sheet select option')].map((o) => o.value);
    expect(options).not.toContain('rania');
    expect(options).not.toContain('omar');
    expect(options).toContain('hana');
  });

  it('warns that shaping in a composed tile ends a board’s certification, and the header says so after', async () => {
    const { app } = await openBoard('recv', 'cfo', { own: true, path: '/data/boards/recv?page=recv-p2' });
    await type(byText(app, '.di-side label', /^Say how this page should change/)!.querySelector('textarea')!, 'compare with last year');
    await click(byText(app, '.di-side button', 'Preview the change'));
    await waitFor(() => !!app.querySelector('[aria-label="Proposed changes"]'));
    expect(app.querySelector('.di-side')?.textContent).toContain('Applying this ends the board’s certification');
    await click(byText(app, '.di-side button', 'Apply'));
    await waitFor(() => app.querySelector('.di-bhead')?.textContent?.includes('Not certified') ?? false);
    expect(toasts()).toContain('The board is no longer certified');
  });
});

describe('writes, focus and links on a board', () => {
  it('moves a tile twice on two quick clicks, without reporting its own first move as someone else’s', async () => {
    const { app, repos } = await openBoard('group');
    await click(byText(app, '.di-bhead button', 'Edit'));
    const move = () => app.querySelector<HTMLButtonElement>('[aria-label="Move Free cash later"]')!;
    const { act } = await import('react');
    await act(async () => {
      move().click();
      move().click();
    });
    await waitFor(() => tiles(app)[2] === 'Free cash');
    await settle();
    expect(toasts()).not.toContain('Someone changed this');
    expect((await repos.boards.get('group')).pages[0].widgets[2].widget).toBe('w-free-cash');
  });

  it('moves focus to the next tile after a tile is removed, not to the page body', async () => {
    const { app } = await openBoard('group');
    await click(byText(app, '.di-bhead button', 'Edit'));
    await click(app.querySelector('[aria-label="Remove Gross margin from this board"]'));
    await click(byText(dialog(), 'button', 'Remove tile'));
    await waitFor(() => !tiles(app).includes('Gross margin'));
    await waitFor(() => document.activeElement?.getAttribute('aria-label') === 'Remove Sales value from this board');
  });

  it('lists a deleted page under Recently deleted on All boards, and restores it from there', async () => {
    const { app, repos } = await openBoard('group');
    const g = await repos.boards.get('group');
    const { act } = await import('react');
    await act(async () => {
      const b = await repos.boards.addPage('group', 'Extra', g.version);
      await repos.boards.removePage('group', b.pages[1].id, b.version);
    });
    await click(byText(app, '.di-bpanel a', /^All boards/));
    await waitFor(() => !!app.querySelector('[aria-label="Restore page Extra (Group position by company)"]'));
    await click(app.querySelector('[aria-label="Restore page Extra (Group position by company)"]'));
    await waitFor(() => toasts().includes('Page “Extra (Group position by company)” restored'));
    expect((await repos.boards.get('group')).pages.map((p) => p.name)).toEqual(['Overview', 'Extra']);
  });

  it('shares a link to the open page with its slicers', async () => {
    const { app } = await openBoard('recv', 'cfo', { path: '/data/boards/recv?page=recv-p3&company=Fakhruddin+Properties' });
    await click(byText(app, '.di-bhead button', 'Share'));
    const link = () => byText(document.querySelector('.di-sheet')!, 'label', /^Link/)!.querySelector('input')!.value;
    expect(link()).toMatch(/\/data\/boards\/recv\?page=recv-p3&company=Fakhruddin\+Properties$/);
    await click(byText(document.querySelector('.di-sheet')!, 'label', /Open on this page/)!.querySelector('input'));
    expect(link()).toMatch(/\/data\/boards\/recv$/);
  });

  it('keeps a tile’s own filters when added to a dashboard from a board with a slicer set', async () => {
    const { app, repos } = await openBoard('recv', 'cfo', { path: '/data/boards/recv?company=Fakhruddin+Properties' });
    await click(app.querySelector('[aria-label="More options for Collections vs plan by project"]'));
    await click(item('Add to a dashboard…'));
    const sheet = () => document.querySelector<HTMLElement>('.di-sheet')!;
    await waitFor(() => !!byText(sheet(), 'legend', 'Filters'));
    await click(byText(sheet(), 'label', /Group position by company/)!.querySelector('input'));
    await click(byText(sheet(), 'label', /Keep this page’s filters/)!.querySelector('input'));
    await click(byText(sheet(), 'button', 'Add'));
    await waitFor(() => toasts().includes('Added to “Group position by company”'));
    const placed = (await repos.boards.get('group')).pages[0].widgets.at(-1)!;
    expect(placed).toMatchObject({ widget: 'w-coll-project', ownFilters: { company: 'Fakhruddin Properties' } });
  });

  it('says plainly when the board does not load', async () => {
    const { app, repos } = await mountDataApp('/data/boards');
    const { DataError } = await import('../../features/data/errors');
    repos.boards.get = () => Promise.reject(new DataError('data_unavailable'));
    await click(byText(app, '.di-bpanel a', /^Cash position/));
    await waitFor(() => app.textContent?.includes('Data unavailable') ?? false);
    expect(byText(app, 'button', 'Try again')).toBeTruthy();
  });
});

describe('a fully locked board', () => {
  it('does not tell the viewer to select bars or open rows', async () => {
    const { app } = await openBoard('recv', 'emp');
    await waitFor(() => app.querySelectorAll('.di-board .di-w .di-lock').length === 7);
    const note = app.querySelector('.di-board .di-page > .di-note')?.textContent ?? '';
    expect(note).toContain('These tiles are outside your data access');
    expect(note).not.toContain('select a bar');
  });
});
