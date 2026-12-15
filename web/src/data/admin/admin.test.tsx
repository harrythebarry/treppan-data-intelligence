import { act } from 'react';
import { afterEach, describe, expect, it } from 'vitest';
import { byText, click, mountDataApp, settle, type, unmountAll, waitFor } from '../test/renderData';

afterEach(unmountAll);

const toastText = () => document.querySelector('.di-toasts')?.textContent ?? '';
const cell = (app: HTMLElement, label: RegExp) => [...app.querySelectorAll<HTMLButtonElement>('.di-ad-cell button')].find((b) => label.test(b.getAttribute('aria-label') ?? ''));
async function choose(select: HTMLSelectElement | null | undefined, value: string) {
  if (!select) throw new Error('no select');
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value')?.set?.call(select, value);
    select.dispatchEvent(new Event('change', { bubbles: true }));
  });
  await settle(3);
}

describe('Admin: roles and access', () => {
  it('cycles a cell, shows the pending bar, refuses to save without a reason, and saves with one into the change log', async () => {
    const { app, repos } = await mountDataApp('/data/admin');
    await waitFor(() => !!app.querySelector('.di-ad-cell'));
    expect(app.querySelectorAll('tbody tr')).toHaveLength(7);
    await click(cell(app, /^Head of department, Cash and treasury: None/));
    expect(cell(app, /^Head of department, Cash and treasury/)?.getAttribute('aria-label')).toBe('Head of department, Cash and treasury: Tracked only, unsaved. Select to change.');
    const bar = app.querySelector('.di-ad-pending')!;
    expect(bar.textContent).toContain('1 unsaved change');
    expect(bar.textContent).toContain('Head of department: Cash and treasury, None → Tracked only');
    await click(byText(bar, 'button', 'Save'));
    expect(bar.querySelector('.di-err')?.textContent).toBe('Every change needs a reason.');
    expect((await repos.access.roles()).find((r) => r.id === 'hod')?.levels.cash).toBe('none');
    await type(bar.querySelector('input')!, 'Heads follow their tracked cash');
    await click(byText(bar, 'button', 'Save'));
    await waitFor(() => !app.querySelector('.di-ad-pending'));
    expect(toastText()).toContain('Saved one change');
    expect((await repos.access.roles()).find((r) => r.id === 'hod')?.levels.cash).toBe('tracked');
    await waitFor(() => !!byText(app, '.di-li', /Head of department: Cash and treasury, None → Tracked only/));
    expect(byText(app, '.di-li', /Heads follow their tracked cash/)).toBeTruthy();
  });

  it('discards unsaved changes, and a cell cycled back to its saved level is no change', async () => {
    const { app } = await mountDataApp('/data/admin');
    await waitFor(() => !!app.querySelector('.di-ad-cell'));
    for (let i = 0; i < 4; i += 1) await click(cell(app, /^Team member, Sales/));
    expect(app.querySelector('.di-ad-pending')).toBeNull();
    await click(cell(app, /^Team member, Sales/));
    await click(byText(app.querySelector('.di-ad-pending')!, 'button', 'Discard'));
    expect(app.querySelector('.di-ad-pending')).toBeNull();
    expect(cell(app, /^Team member, Sales/)?.getAttribute('aria-label')).toMatch(/: None\. Select/);
  });

  it('changes a role’s parts and finance controls through the same pending bar', async () => {
    const { app, repos } = await mountDataApp('/data/admin');
    await waitFor(() => !!app.querySelector('.di-ad-rolebtn'));
    await click(byText(app, '.di-ad-rolebtn', /^Team member/));
    const panel = app.querySelector('[aria-label="Role: Team member"]')!;
    await click(byText(panel, 'label', /Evidence: review cases/)?.querySelector('input'));
    await click(byText(panel, 'label', /Sign off KPIs/)?.querySelector('input'));
    const bar = app.querySelector('.di-ad-pending')!;
    expect(bar.textContent).toContain('2 unsaved changes');
    await type(bar.querySelector('input')!, 'Team members review their own cases');
    await click(byText(bar, 'button', 'Save'));
    await waitFor(() => !app.querySelector('.di-ad-pending'));
    expect((await repos.access.roles()).find((r) => r.id === 'emp')).toMatchObject({ parts: { evidence: true }, certify: true });
  });

  it('previews the app as a role from its panel', async () => {
    const { app, repos } = await mountDataApp('/data/admin');
    await waitFor(() => !!app.querySelector('.di-ad-rolebtn'));
    await click(byText(app, '.di-ad-rolebtn', /^Team member/));
    await click(byText(app, 'button', 'Preview as Team member'));
    await waitFor(() => !app.querySelector('.di-ad-matrix'));
    expect(repos.store.viewer).toBe('emp');
    expect(document.title).toBe('Today · Data Intelligence');
  });

  it('is closed to a role without data.access:manage', async () => {
    const { app } = await mountDataApp('/data/admin', 'ceo');
    expect(app.textContent).toContain('Your role does not include Admin.');
  });
});

describe('Admin: effective access, who can see, recently deleted, audit', () => {
  it('works out a person’s effective access with the reason for each domain', async () => {
    const { app } = await mountDataApp('/data/admin/people');
    await waitFor(() => !!app.querySelector('select'));
    await choose(app.querySelector('select'), 'karim');
    await waitFor(() => !!byText(app, 'th', 'Receivables'));
    const row = byText(app, 'tr', /^Receivables/)!;
    expect(row.textContent).toContain('Tracked only');
    expect(row.textContent).toContain('only the figure on a task they own, raised or watch');
    expect(byText(app, 'tr', /^Cash and treasury/)?.textContent).toContain('No role grants it');
  });

  it('says where a domain is open and whether a role or a Brain permission opened a part', async () => {
    const { app, repos } = await mountDataApp('/data/admin/people');
    const effective = repos.access.effective;
    repos.access.effective = async (person) => ({
      ...(await effective(person)),
      parts: { ...(await effective(person)).parts, boards: true, publish: true, lens: false },
      opens: { receivables: [{ business: 'Development', projects: ['TRT'] }], cash: [] },
      openedBy: { boards: ['role'], publish: ['role', 'brain'] },
    });
    await waitFor(() => !!app.querySelector('select'));
    await choose(app.querySelector('select'), 'omar');
    await waitFor(() => !!byText(app, '.di-chips li', /by their role and a Brain permission/));
    expect(byText(app, 'tr', /^Receivables/)?.textContent).toContain('in Development (TRT)');
    const chips = [...app.querySelectorAll('.di-chips li')].map((c) => c.textContent ?? '');
    expect(chips.filter((c) => c.includes('by their role'))).toHaveLength(2);
    expect(chips.filter((c) => c.startsWith('No')).some((c) => c.includes(' by '))).toBe(false);
  });

  it('lists who can see a domain, and picks the domain from a KPI', async () => {
    const { app } = await mountDataApp('/data/admin/who');
    await waitFor(() => !!app.querySelector('tbody tr'));
    expect(app.querySelectorAll('tbody tr')).toHaveLength(7);
    const kpi = [...app.querySelectorAll('select')][1];
    await waitFor(() => kpi.options.length > 2);
    await choose(kpi, 'FREE_CASH');
    await waitFor(() => app.querySelectorAll('tbody tr').length === 3);
    expect(app.textContent).toContain('Free cash is in Cash and treasury, owned by Treasury.');
  });

  it('restores a deleted item from Recently deleted', async () => {
    const { app, repos } = await mountDataApp('/data/admin/deleted');
    await waitFor(() => !!app.querySelector('.di-empty'));
    expect(app.textContent).toContain('Nothing was deleted in the last 30 days');
    await act(async () => {
      const t = await repos.evidence.task('FIN-41');
      await repos.evidence.untagKpi('FIN-41', t.version);
    });
    await waitFor(() => !!app.querySelector('tbody tr'));
    expect(app.querySelector('tbody tr')?.textContent).toContain('KPI tag');
    await click(app.querySelector('[aria-label="Restore KPI tag KPI tag on FIN-41"]'));
    await waitFor(() => !!app.querySelector('.di-empty'));
    expect(toastText()).toContain('KPI tag “KPI tag on FIN-41” restored');
    expect((await repos.evidence.task('FIN-41')).kpi).toMatchObject({ kpi: 'COLLECTIONS', atRaise: 78.4 });
  });

  it('searches the audit and filters it by kind of object', async () => {
    const { app } = await mountDataApp('/data/admin/audit');
    await waitFor(() => !!app.querySelector('tbody tr'));
    expect(app.querySelectorAll('tbody tr').length).toBe(3);
    await type(app.querySelector<HTMLInputElement>('input[type="search"]')!, 'broker');
    await waitFor(() => app.querySelectorAll('tbody tr').length === 1);
    expect(app.querySelector('tbody tr')?.textContent).toContain('Broker statements for collections');
    await type(app.querySelector<HTMLInputElement>('input[type="search"]')!, 'nothing like this');
    await waitFor(() => (app.textContent ?? '').includes('No entries match'));
    expect(byText(app, 'button', 'Export CSV')?.hasAttribute('disabled')).toBe(true);
  });
});
