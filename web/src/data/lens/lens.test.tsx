import { act } from 'react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, describe, expect, it } from 'vitest';
import { DataError } from '../../features/data/errors';
import { createMockDataRepositories } from '../../features/data/mock';
import DataApp from '../DataApp';
import { byText, click, mountDataApp, mountNode, settle, type, unmountAll, waitFor } from '../test/renderData';

afterEach(unmountAll);

async function choose(select: HTMLSelectElement, value: string) {
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value')?.set?.call(select, value);
    select.dispatchEvent(new Event('change', { bubbles: true }));
  });
  await settle(3);
}
const field = (root: ParentNode, label: RegExp) => byText(root, 'label', label)?.querySelector('input, select, textarea') as HTMLInputElement & HTMLSelectElement & HTMLTextAreaElement;
const toasts = () => document.querySelector('.di-toasts')?.textContent ?? '';
const dialog = () => document.querySelector<HTMLElement>('.di-dialog')!;
const sheet = () => document.querySelector<HTMLElement>('.di-sheet')!;

describe('Data Lens signals', () => {
  it('lists open signals by severity and filters them from the panel', async () => {
    const { app, repos } = await mountDataApp('/data/lens');
    const rows = [...app.querySelectorAll('.di-sig-list tbody tr')];
    expect(rows.map((r) => r.querySelector('.di-sig-link')?.textContent)).toEqual([
      'Tréppan Tower collections below plan',
      'Free cash covers fewer weeks than the objective',
      'Maimoon Gardens arrears over 90 days rising',
      'New instalment status “Broker hold”',
      'New column “retention_flag” on vendor invoices',
    ]);
    /* All open counts what Home's sidebar counts: acknowledged signals have their own filter. */
    const summary = await repos.home.summary();
    expect(byText(app, '.di-panel a', /^All open/)?.querySelector('.di-n')?.textContent).toBe(String(summary.modules.lens.count));
    await click(byText(app, '.di-panel a', /^Acknowledged/));
    expect([...app.querySelectorAll('.di-sig-list tbody tr')].map((r) => r.querySelector('.di-sig-link')?.textContent)).toEqual(['Tréppan Serenique collections below plan']);
    await click(byText(app, '.di-panel a', /^Escalated/));
    expect([...app.querySelectorAll('.di-sig-list tbody tr')]).toHaveLength(1);
    /* The CFO demo owns the runway signal, so Assigned to me shows something. */
    await click(byText(app, '.di-panel a', /^Assigned to me/));
    expect([...app.querySelectorAll('.di-sig-list tbody tr')].map((r) => r.querySelector('.di-sig-link')?.textContent)).toEqual(['Free cash covers fewer weeks than the objective']);
  });

  it('shows a signal with its KPI and lens drawn on it, then the slice’s own trend and the lens behind it', async () => {
    const { app } = await mountDataApp('/data/lens/s1');
    await waitFor(() => !!app.querySelector('.di-sig figure.di-lz'));
    const detail = app.querySelector<HTMLElement>('.di-sig')!;
    expect(detail.querySelector('h2')?.textContent).toBe('Tréppan Tower collections below plan');
    const lz = detail.querySelector('figure.di-lz')!;
    expect(lz.textContent).toContain('Collections vs plan');
    expect(lz.textContent).toContain('Breached');
    expect(lz.querySelector('.di-lz-goal')).toBeTruthy();
    expect(detail.querySelector('.di-sig-slice')?.textContent).toContain('Now 78.4% against an objective of 90.0%');
    expect(detail.querySelector('.di-sig-lens')?.textContent).toContain('Lens: Collections against plan');
    expect(document.title).not.toMatch(/\d/);
  });

  it('dismisses a signal only with a reason, then reopens it', async () => {
    const { app, repos } = await mountDataApp('/data/lens/s3');
    await click(byText(app, 'button', 'Dismiss…'));
    const reason = field(app, /^Why dismiss it/);
    expect(document.activeElement).toBe(reason);
    await click(byText(app, '.di-sig-form button', 'Dismiss'));
    expect(app.textContent).toContain('Say why: the reason is kept for the audit.');
    expect((await repos.lens.signal('s3')).state).toBe('new');
    await type(reason, 'Known timing: the broker plan covers it');
    await click(byText(app, '.di-sig-form button', 'Dismiss'));
    await settle();
    expect((await repos.lens.signal('s3')).state).toBe('dismissed');
    expect(toasts()).toContain('Signal dismissed');
    await waitFor(() => !!app.querySelector('.di-sig')?.textContent?.includes('Dismissed: “Known timing'));
    await click(byText(app, '.di-sig button', 'Reopen'));
    await settle();
    expect((await repos.lens.signal('s3')).state).toBe('new');
  });

  it('acknowledges and snoozes a signal until a later day', async () => {
    const { app, repos } = await mountDataApp('/data/lens/s4');
    await click(byText(app, '.di-sig button', 'Acknowledge'));
    await settle();
    expect((await repos.lens.signal('s4')).state).toBe('acknowledged');
    await click(byText(app, '.di-sig button', 'Snooze until…'));
    const date = field(app, /^Snooze until/);
    await type(date, '2020-01-01');
    await click(byText(app, '.di-sig-form button', 'Snooze'));
    expect(app.textContent).toContain('Choose a day after today.');
    await type(date, '2099-12-01');
    await click(byText(app, '.di-sig-form button', 'Snooze'));
    await settle();
    expect((await repos.lens.signal('s4')).state).toBe('snoozed');
    expect(toasts()).toMatch(/Signal snoozed until 1 Dec/);
  });

  it('opens a Dataroom on the signal, and finds the same room the second time', async () => {
    const { app, repos } = await mountDataApp('/data/lens/s3');
    const before = (await repos.rooms.list()).length;
    await click(byText(app, '.di-sig button', 'Open a Dataroom'));
    await settle();
    const rooms = await repos.rooms.list();
    expect(rooms).toHaveLength(before + 1);
    expect(rooms.find((r) => r.subject.kind === 'signal' && r.subject.ref === 's3')?.title).toBe('Maimoon Gardens arrears over 90 days rising');
  });
});

describe('Data Lens lenses', () => {
  it('draws every lens on its KPI as cards, and as a table on request', async () => {
    const { app } = await mountDataApp('/data/lens/lenses');
    await waitFor(() => app.querySelectorAll('.di-lcard figure.di-lz').length >= 7);
    const card = app.querySelector<HTMLElement>('#lens-collections')!;
    expect(card.querySelector('figure.di-lz')?.textContent).toContain('Breached');
    expect(card.querySelector('.di-lz-goal')).toBeTruthy();
    expect(app.querySelector('#lens-recon')?.textContent).toContain('Holds');
    expect(app.querySelector('#lens-dso')?.textContent).toContain('Proposed');
    expect(app.querySelector('#lens-dso')?.textContent).toContain('Not running');
    await click(byText(app, '.di-vt button', 'Table'));
    expect(app.querySelector('.di-vt button[aria-pressed="true"]')?.textContent).toBe('Table');
    const rows = [...app.querySelectorAll('.di-table tbody tr')];
    expect(rows).toHaveLength(8);
    expect(rows[0].textContent).toContain('Objective: at least 90.0%');
  });

  it('creates a lens tied to a KPI, with a preview that follows the KPI, the rule and the value', async () => {
    const { app, repos } = await mountDataApp('/data/lens/lenses');
    await click(byText(app, 'button', '+ New lens'));
    const s = sheet();
    expect(s.textContent).toContain('Choose a KPI to see it here');
    await click(byText(s, 'button', 'Create lens'));
    expect(s.textContent).toContain('A lens is always tied to a KPI: choose one.');
    expect(s.textContent).toContain('Give the lens a name.');
    await type(field(s, /^Name/), 'Buyers pay on time');
    await type(field(s, /^Objective/), 'Buyers pay within the agreed days of falling due');
    await choose(field(s, /^KPI/), 'DSO');
    await waitFor(() => !!s.querySelector('.di-lens-prev figure.di-lz'));
    const prev = () => s.querySelector('.di-lens-prev figure.di-lz')!;
    expect(prev().textContent).toContain('Days sales outstanding');
    expect(field(s, /^Value/).value).toBe('45');
    expect(prev().querySelector('.di-lz-gt')?.textContent).toBe('≤ 45 days');
    expect(prev().textContent).toContain('Breached');
    await type(field(s, /^Value/), '70');
    expect(prev().querySelector('.di-lz-gt')?.textContent).toBe('≤ 70 days');
    expect(prev().textContent).toContain('Holds');
    await choose(field(s, /^Holds when/), 'none');
    expect(prev().querySelector('.di-lz-goal')).toBeNull();
    await choose(field(s, /^Holds when/), 'max');
    await click(byText(s, 'button', 'Create lens'));
    await settle();
    expect(document.querySelector('.di-sheet')).toBeNull();
    expect(toasts()).toContain('Lens “Buyers pay on time” created');
    const made = (await repos.lens.lenses()).find((l) => l.name === 'Buyers pay on time');
    expect(made).toMatchObject({ kpi: 'DSO', goal: { op: 'max', value: 70 }, status: 'active' });
  });

  it('edits a lens and refuses a figure in its name', async () => {
    const { app, repos } = await mountDataApp('/data/lens/lenses');
    await click(app.querySelector('[aria-label="Edit Bank lines unmatched"]'));
    const s = sheet();
    expect(field(s, /^Value/).value).toBe('40');
    await type(field(s, /^Name/), 'Bank lines over 5 days');
    await click(byText(s, 'button', 'Save changes'));
    expect(s.textContent).toContain('A name carries names and directions, never a figure.');
    await type(field(s, /^Name/), 'Bank lines left unmatched');
    await type(field(s, /^Value/), '30');
    await click(byText(s, 'button', 'Save changes'));
    await settle();
    expect(await repos.lens.lens('recon')).toMatchObject({ name: 'Bank lines left unmatched', goal: { op: 'max', value: 30 }, version: 2 });
  });

  it('deletes a lens after naming what closes, and Undo brings it and its signals back', async () => {
    const { app, repos } = await mountDataApp('/data/lens/lenses');
    await click(app.querySelector('[aria-label="Delete Collections against plan"]'));
    expect(dialog().textContent).toContain('2 signals close as “Lens removed”');
    expect(dialog().textContent).toContain('1 widget stops showing its signals');
    await click(byText(dialog(), 'button', 'Delete lens'));
    await settle();
    expect((await repos.lens.lenses()).map((l) => l.id)).not.toContain('collections');
    expect((await repos.lens.signal('s1')).state).toBe('lens_removed');
    expect(app.querySelector('#lens-collections')).toBeNull();
    await click(byText(document.body, '.di-toast button', 'Undo'));
    await settle();
    expect((await repos.lens.signal('s1')).state).toBe('escalated');
    await waitFor(() => !!app.querySelector('#lens-collections'));
    expect(app.querySelector('#lens-collections')).toBeTruthy();
  });

  it('pauses and resumes a lens, and subscribes to one', async () => {
    const { app, repos } = await mountDataApp('/data/lens/lenses');
    await click(app.querySelector('[aria-label="Pause Liquidity runway"]'));
    await settle();
    expect((await repos.lens.lens('runway')).status).toBe('paused');
    await waitFor(() => !!app.querySelector('[aria-label="Resume Liquidity runway"]'));
    expect(app.querySelector('#lens-runway')?.textContent).toContain('Not running');
    await click(app.querySelector('[aria-label="Resume Liquidity runway"]'));
    await settle();
    expect((await repos.lens.lens('runway')).status).toBe('active');
    await click(app.querySelector('[aria-label="Subscribe to Liquidity runway"]'));
    await settle();
    expect(await repos.lens.subscriptions()).toContainEqual({ lens: 'runway', widget: 'w-free-cash' });
  });

  it('proposes a lens without the manage right; the CFO approves or rejects proposals', async () => {
    const ceo = await mountDataApp('/data/lens/lenses', 'ceo');
    expect(ceo.app.querySelector('#lens-dso')?.textContent).toContain('Awaiting Receivables');
    expect(ceo.app.querySelector('[aria-label="Approve Days sales outstanding"]')).toBeNull();
    expect(ceo.app.querySelector('[aria-label="Edit Days sales outstanding"]')).toBeTruthy();
    expect(ceo.app.querySelector('[aria-label="Edit Collections against plan"]')).toBeNull();
    await click(byText(ceo.app, 'button', '+ New lens'));
    expect(byText(sheet(), 'button', 'Propose lens')).toBeTruthy();
    unmountAll();

    const { app, repos } = await mountDataApp('/data/lens/lenses');
    await click(app.querySelector('[aria-label="Reject Days sales outstanding"]'));
    await click(byText(dialog(), 'button', 'Reject proposal'));
    await settle();
    expect((await repos.lens.lenses()).map((l) => l.id)).not.toContain('dso');
    const undo = [...document.querySelectorAll<HTMLElement>('.di-toast')].find((t) => t.textContent?.includes('rejected'))!;
    await click(byText(undo, 'button', 'Undo'));
    await settle();
    expect((await repos.lens.lens('dso')).status).toBe('proposed');
    await waitFor(() => !!app.querySelector('[aria-label="Approve Days sales outstanding"]'));
    await click(app.querySelector('[aria-label="Approve Days sales outstanding"]'));
    await settle();
    expect((await repos.lens.lens('dso')).status).toBe('active');
    expect(toasts()).toContain('“Days sales outstanding” approved');
  });
});

describe('My alerts and My watches', () => {
  it('edits an alert in place, pauses it, and deletes it with Undo', async () => {
    const { app, repos } = await mountDataApp('/data/lens/alerts');
    await waitFor(() => !!app.querySelector('.di-table tbody tr'));
    expect(app.querySelector('.di-table tbody')?.textContent).toContain('Any project, below 85.0%');
    await click(byText(app, '.di-table button', 'Edit'));
    const value = field(app, /^Value/);
    await type(value, 'lots');
    await click(byText(app, '.di-editrow button', 'Save'));
    expect(app.textContent).toContain('Give the value as a number.');
    await type(value, '80');
    await click(byText(app, '.di-editrow button', 'Save'));
    await settle();
    expect((await repos.lens.alerts())[0].value).toBe(80);
    expect(document.activeElement?.textContent).toBe('Edit');
    await click(byText(app, '.di-table button', 'Pause'));
    await settle();
    expect((await repos.lens.alerts())[0].status).toBe('paused');
    await click(byText(app, '.di-table button', 'Delete'));
    await click(byText(dialog(), 'button', 'Delete alert'));
    await settle();
    expect(await repos.lens.alerts()).toHaveLength(0);
    await waitFor(() => !!app.textContent?.includes('No alerts yet.'));
    await click(byText(document.body, '.di-toast button', 'Undo'));
    await settle();
    expect(await repos.lens.alerts()).toHaveLength(1);
  });

  it('stops watching with Undo, and unsubscribes from a lens', async () => {
    const { app, repos } = await mountDataApp('/data/lens/watches');
    await waitFor(() => !!app.querySelector('[aria-label="Unsubscribe from Collections against plan"]'));
    await click(byText(app, 'button', 'Stop watching'));
    await click(byText(dialog(), 'button', 'Stop watching'));
    await settle();
    expect(await repos.lens.watches()).toHaveLength(0);
    await click(app.querySelector('[aria-label="Unsubscribe from Collections against plan"]'));
    await click(byText(dialog(), 'button', 'Unsubscribe'));
    await settle();
    expect(await repos.lens.subscriptions()).toEqual([]);
    const undos = [...document.querySelectorAll<HTMLElement>('.di-toast')].filter((t) => t.textContent?.includes('Unsubscribed'));
    await click(byText(undos[0], 'button', 'Undo'));
    await settle();
    expect(await repos.lens.subscriptions()).toEqual([{ lens: 'collections', widget: 'w-coll-project' }]);
  });
});

describe('Data Lens and access', () => {
  it('locks the module for a Team member but opens their own alerts and watches, with no figures', async () => {
    const lens = await mountDataApp('/data/lens', 'emp');
    expect(lens.app.textContent).toContain('Your role does not include Data Lens.');
    unmountAll();
    const alerts = await mountDataApp('/data/lens/alerts', 'emp');
    await waitFor(() => !!alerts.app.textContent?.includes('No alerts yet.'));
    expect(alerts.app.querySelector('.di-panel')?.textContent).not.toContain('All lenses');
    expect(alerts.app.querySelector('.di-main')?.textContent).not.toMatch(/AED|%/);
    unmountAll();
    const watches = await mountDataApp('/data/lens/watches', 'emp');
    await waitFor(() => !!watches.app.textContent?.includes('You watch nothing yet.'));
    expect(watches.app.textContent).not.toContain('Lenses you subscribe to');
  });

  it('draws a lock instead of the KPI and its objective when the person’s access does not cover it', async () => {
    const repos = createMockDataRepositories({ fresh: true, latency: 0, persona: 'ceo' });
    const ceo = repos.store.roles.find((r) => r.id === 'ceo')!;
    ceo.levels.cash = 'none';
    try {
      localStorage.setItem('di-preview', JSON.stringify({ user: '', persona: 'ceo' }));
    } catch {
      /* jsdom has storage */
    }
    const host = mountNode(
      <MemoryRouter initialEntries={['/data/lens/lenses']}>
        <Routes>
          <Route path="/data/*" element={<DataApp repositories={repos} />} />
        </Routes>
      </MemoryRouter>,
    );
    await settle();
    await waitFor(() => !!host.querySelector('#lens-runway .di-lock') && !!host.querySelector('#lens-collections figure.di-lz'));
    const runway = host.querySelector('#lens-runway')!;
    expect(runway.textContent).toContain('Outside your data access');
    expect(runway.textContent).not.toContain('AED');
    expect(runway.querySelector('.di-lz-goal')).toBeNull();
    await click(byText(host, '.di-vt button', 'Table'));
    expect(host.querySelector('#lens-runway')?.textContent).toContain('Objective outside your data access');
  });
});

/* ------------------------------------------------------------------ fixes from review */

async function mountWith(path: string, repos: ReturnType<typeof createMockDataRepositories>) {
  try {
    localStorage.setItem('di-preview', JSON.stringify({ user: '', persona: 'cfo' }));
  } catch {
    /* jsdom has storage */
  }
  const host = mountNode(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/data/*" element={<DataApp repositories={repos} />} />
      </Routes>
    </MemoryRouter>,
  );
  await settle();
  await waitFor(() => !!host.querySelector('.di-main:not([aria-busy="true"])'));
  return host;
}

describe('Data Lens signal detail', () => {
  it('shows a signal whose lens was removed as not running, never as holding', async () => {
    const { app, repos } = await mountDataApp('/data/lens/lenses');
    await click(app.querySelector('[aria-label="Delete Collections against plan"]'));
    await click(byText(dialog(), 'button', 'Delete lens'));
    await settle();
    unmountAll();
    const host = await mountWith('/data/lens/s1', repos);
    await waitFor(() => !!host.querySelector('.di-sig figure.di-lz'));
    const lz = host.querySelector('.di-sig figure.di-lz')!;
    expect(lz.getAttribute('data-verdict')).toBe('not_running');
    expect(lz.textContent).toContain('Not running');
    expect(lz.textContent).not.toContain('Holds');
    expect(lz.textContent).toContain('Lens removed: no objective is drawn');
    expect(host.querySelector('.di-sig-hist')?.textContent).toMatch(/Closed .* by Rania Aziz: its lens was deleted/);
  });

  it('draws the signal’s own KPI, and names every KPI its lens watches', async () => {
    const { app } = await mountDataApp('/data/lens/s6');
    await waitFor(() => !!app.querySelector('.di-sig figure.di-lz'));
    const lz = app.querySelector('.di-sig figure.di-lz')!;
    expect(lz.getAttribute('data-kpi')).toBe('AP_DUE_30');
    expect(lz.textContent).toContain('Payables due in 30 days');
    expect(lz.textContent).not.toContain('Breached');
    expect(app.querySelector('.di-sig-lens')?.textContent).toContain('Collections vs plan · every source');
    expect(app.querySelector('.di-sig-lens')?.textContent).not.toContain('COLLECTIONS');
    expect(app.querySelector('.di-sig-slice h3')?.textContent).toBe('What changed in ERP payables');
    expect(app.querySelector('.di-sig-hist')?.textContent).toContain('when a new value appeared in ERP payables');
  });

  it('writes a slice’s trend in its own measure', async () => {
    const { app } = await mountDataApp('/data/lens/s2');
    await waitFor(() => !!app.querySelector('.di-sig-slice svg'));
    expect(app.querySelector('.di-sig-slice')?.textContent).toContain('Now 11 weeks covered against an objective of 13 weeks covered');
  });

  it('keeps the history over Dismiss and Reopen, and an escalated signal reopens escalated', async () => {
    const { app, repos } = await mountDataApp('/data/lens/s1');
    await click(byText(app, 'button', 'Dismiss…'));
    await type(field(app, /^Why dismiss it/), 'Known: the broker plan covers it');
    await click(byText(app, '.di-sig-form button', 'Dismiss'));
    await settle();
    expect(document.activeElement?.id).toBe('di-sig-h');
    await waitFor(() => !!byText(app, '.di-sig button', 'Reopen'));
    expect(app.querySelector('.di-sig-hist')?.textContent).not.toMatch(/Dismissed · Dismissed/);
    await click(byText(app, '.di-sig button', 'Reopen'));
    await settle();
    expect((await repos.lens.signal('s1')).state).toBe('escalated');
    expect(document.activeElement?.id).toBe('di-sig-h');
    const hist = app.querySelector('.di-sig-hist')?.textContent ?? '';
    expect(hist).toContain('Dismissed');
    expect(hist).toContain('“Known: the broker plan covers it”');
    expect(hist).toContain('Reopened');
    expect(hist).toContain('back to escalated');
  });

  it('keeps focus on the signal after Acknowledge and Snooze, not on the page', async () => {
    const { app } = await mountDataApp('/data/lens/s4');
    const ack = byText(app, '.di-sig button', 'Acknowledge')!;
    ack.focus();
    await click(ack);
    await settle();
    expect(document.activeElement?.id).toBe('di-sig-h');
    await click(byText(app, '.di-sig button', 'Snooze until…'));
    await type(field(app, /^Snooze until/), '2099-12-01');
    await click(byText(app, '.di-sig-form button', 'Snooze'));
    await settle();
    expect(document.activeElement?.id).toBe('di-sig-h');
  });
});

describe('Data Lens lens sheet', () => {
  it('keeps a lens with signals in hand on its KPI, and resets the goal when another lens switches KPI', async () => {
    const { app } = await mountDataApp('/data/lens/lenses');
    const edit = app.querySelector<HTMLElement>('[aria-label="Edit Liquidity runway"]')!;
    edit.focus();
    await click(edit);
    expect(field(sheet(), /^KPI/).disabled).toBe(true);
    expect(sheet().textContent).toContain('It has signals in hand on this KPI');
    await click(byText(sheet(), 'button', 'Cancel'));
    await settle();
    await waitFor(() => document.activeElement?.getAttribute('aria-label') === 'Edit Liquidity runway');
    expect(document.activeElement?.getAttribute('aria-label')).toBe('Edit Liquidity runway');
    await click(app.querySelector('[aria-label="Edit Bank lines unmatched"]'));
    const s = sheet();
    expect(field(s, /^Value/).value).toBe('40');
    await choose(field(s, /^KPI/), 'COLLECTIONS');
    expect(field(s, /^Value/).value).toBe('90');
    expect(field(s, /^Holds when/).value).toBe('min');
    expect(byText(s, 'label', /^Value/)?.textContent).toContain('(%)');
  });

  it('keeps a line and an empty value for a KPI without a target, clears errors on change, and gives no verdict without a number', async () => {
    const { app } = await mountDataApp('/data/lens/lenses');
    await click(byText(app, 'button', '+ New lens'));
    const s = sheet();
    await click(byText(s, 'button', 'Create lens'));
    expect(s.textContent).toContain('A lens is always tied to a KPI: choose one.');
    await choose(field(s, /^KPI/), 'FREE_CASH');
    expect(s.textContent).not.toContain('A lens is always tied to a KPI: choose one.');
    expect(field(s, /^Holds when/).value).toBe('min');
    expect(field(s, /^Value/).disabled).toBe(false);
    expect(field(s, /^Value/).value).toBe('');
    expect(s.textContent).toContain('This KPI has no target');
    await waitFor(() => !!s.querySelector('.di-lens-prev figure.di-lz'));
    await choose(field(s, /^Holds when/), 'max');
    await type(field(s, /^Value/), 'abc');
    const prev = s.querySelector('.di-lens-prev figure.di-lz')!;
    expect(prev.getAttribute('data-verdict')).toBeNull();
    expect(prev.textContent).not.toContain('Holds');
    await click(byText(s, 'button', 'Cancel'));
    await settle();
    await waitFor(() => document.activeElement?.textContent === '+ New lens');
    expect(document.activeElement?.textContent).toBe('+ New lens');
  });

  it('returns focus to New lens after deleting or rejecting a lens', async () => {
    const { app } = await mountDataApp('/data/lens/lenses');
    await click(app.querySelector('[aria-label="Delete Bank lines unmatched"]'));
    await click(byText(dialog(), 'button', 'Delete lens'));
    await settle();
    expect(document.activeElement?.textContent).toBe('+ New lens');
    await click(app.querySelector('[aria-label="Reject Days sales outstanding"]'));
    await click(byText(dialog(), 'button', 'Reject proposal'));
    await settle();
    expect(document.activeElement?.textContent).toBe('+ New lens');
  });
});

describe('My alerts and My watches, reviewed', () => {
  it('offers Also tell only to people whose access covers the figure, and keeps focus on Pause', async () => {
    const { app } = await mountDataApp('/data/lens/alerts');
    await waitFor(() => !!app.querySelector('.di-table tbody tr'));
    const pause = byText(app, '.di-table button', 'Pause')!;
    pause.focus();
    await click(pause);
    await settle();
    expect(document.activeElement?.textContent).toBe('Resume');
    await click(byText(app, '.di-table button', 'Edit'));
    await waitFor(() => [...field(app, /^Also tell/).options].some((o) => o.value === 'hana'));
    const names = [...field(app, /^Also tell/).options].map((o) => o.value);
    expect(names).toContain('hana');
    expect(names).not.toContain('yousef');
  });

  it('focuses the page heading after an alert is deleted, and the section heading after Unsubscribe', async () => {
    const alerts = await mountDataApp('/data/lens/alerts');
    await waitFor(() => !!alerts.app.querySelector('.di-table tbody tr'));
    await click(byText(alerts.app, '.di-table button', 'Delete'));
    await click(byText(dialog(), 'button', 'Delete alert'));
    await settle();
    expect(document.activeElement?.textContent).toBe('My alerts');
    unmountAll();
    const { app } = await mountDataApp('/data/lens/watches');
    await waitFor(() => !!app.querySelector('[aria-label="Unsubscribe from Collections against plan"]'));
    await click(app.querySelector('[aria-label="Unsubscribe from Collections against plan"]'));
    await click(byText(dialog(), 'button', 'Unsubscribe'));
    await settle();
    expect(document.activeElement?.textContent).toBe('Lenses you subscribe to');
  });

  it('shows the data date on My alerts and My watches, amber when the load is stale', async () => {
    const repos = createMockDataRepositories({ fresh: true, latency: 0, persona: 'cfo' });
    const summary = repos.home.summary.bind(repos.home);
    repos.home.summary = async () => {
      const s = await summary();
      return { ...s, load: { ...s.load, stale: true } };
    };
    const host = await mountWith('/data/lens/alerts', repos);
    await waitFor(() => !!host.querySelector('.di-main .di-fresh'));
    expect(host.querySelector('.di-main .di-fresh')?.className).toContain('stale');
    expect(host.querySelector('.di-main .di-fresh')?.textContent).toContain('stale');
    unmountAll();
    const watches = await mountWith('/data/lens/watches', createMockDataRepositories({ fresh: true, latency: 0, persona: 'cfo' }));
    await waitFor(() => !!watches.querySelector('.di-main .di-fresh'));
    expect(watches.querySelector('.di-main .di-fresh')?.textContent).toContain('Data as of');
  });

  it('says the data is unavailable, with Try again, when signals, lenses or alerts do not load', async () => {
    for (const [path, broken] of [
      ['/data/lens', 'signals'],
      ['/data/lens/lenses', 'lenses'],
      ['/data/lens/alerts', 'alerts'],
    ] as const) {
      const repos = createMockDataRepositories({ fresh: true, latency: 0, persona: 'cfo' });
      (repos.lens as unknown as Record<string, () => Promise<never>>)[broken] = () => Promise.reject(new DataError('data_unavailable'));
      const host = await mountWith(path, repos);
      await waitFor(() => !!host.querySelector('.di-main')?.textContent?.includes('Data unavailable'));
      expect(host.querySelector('.di-main')?.textContent).toContain('Data unavailable');
      expect(byText(host, '.di-main button', 'Try again')).toBeTruthy();
      unmountAll();
    }
  });
});
